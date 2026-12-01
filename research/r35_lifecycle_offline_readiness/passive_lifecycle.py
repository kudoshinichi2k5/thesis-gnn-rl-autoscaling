"""Offline-only reducer for existing Pod/EndpointSlice snapshots and watch envelopes.

No Kubernetes client, network call, or mutating entrypoint. A missing object is
an observation interval, never a fabricated DELETED/terminated container event.
"""
from __future__ import annotations

import math


def _pod(p, observed_epoch, request_fn=None):
    meta, spec, status = p.get("metadata", {}), p.get("spec"), p.get("status", {})
    if meta:
        uid, rv = meta.get("uid"), meta.get("resourceVersion")
        owners = meta.get("ownerReferences", [])
        node = (spec or {}).get("nodeName")
        deletion = meta.get("deletionTimestamp")
        conditions = status.get("conditions", [])
        app = status.get("containerStatuses")
        sidecars = status.get("initContainerStatuses")
        source_epoch = p.get("source_epoch")
    else:  # Historical v5 normalized lifecycle snapshot; resource spec absent.
        uid, rv = p.get("uid"), p.get("resource_version")
        owners, node = p.get("owners", []), p.get("node_name")
        deletion, conditions = p.get("deletion_timestamp"), p.get("conditions", [])
        app, sidecars, source_epoch = p.get("container_statuses"), None, None
    if not uid:
        raise ValueError("Pod UID missing")
    def containers(rows, native=False):
        if rows is None:
            return None
        out = {}
        for row in rows:
            if native and row.get("name") != "istio-proxy":
                continue
            out[row["name"]] = {
                "current_terminated": row.get("state", {}).get("terminated"),
                "current_finished_at": row.get("state", {}).get("terminated", {}).get("finishedAt"),
                "last_state_terminated": row.get("lastState", {}).get("terminated"),
                "restart_count": row.get("restartCount"),
                "container_id": row.get("containerID"),
            }
        return out
    try:
        request = request_fn(spec) if spec is not None and request_fn is not None else None
    except Exception as exc:
        request = None
        request_error = type(exc).__name__ + ":" + str(exc)
    else:
        request_error = None
    return {"uid": uid, "resource_version": rv, "name": meta.get("name", p.get("name")),
            "owners": owners, "node": node, "deletion_timestamp": deletion,
            "conditions": conditions, "app_container_statuses": containers(app),
            "native_sidecar_init_statuses": containers(sidecars, native=True),
            "effective_full_pod_request": request, "request_error": request_error,
            "source_epoch": source_epoch, "observed_epoch": observed_epoch,
            "missing": [key for key, value in (("resource_version", rv),
                      ("owner", owners), ("node", node), ("app_status", app),
                      ("native_sidecar_init_status", sidecars), ("full_pod_request", request))
                      if value is None or value == []]}


def _endpoints(slices, observed_epoch):
    rows = {}
    for obj in slices:
        meta = obj.get("metadata", {})
        service = (meta.get("labels", {}).get("kubernetes.io/service-name") or
                   obj.get("service_name"))
        for endpoint in obj.get("endpoints", []):
            ref = endpoint.get("targetRef") or endpoint.get("target_ref") or {}
            uid = ref.get("uid")
            if not uid:
                continue
            conditions = endpoint.get("conditions") or {}
            rows[uid] = {"target_uid": uid, "service": service,
                         "slice_name": meta.get("name", obj.get("name")),
                         "ready": conditions.get("ready"),
                         "serving": conditions.get("serving"),
                         "terminating": conditions.get("terminating"),
                         "source_epoch": obj.get("source_epoch"),
                         "observed_epoch": observed_epoch}
    return rows


class PassiveLifecycle:
    def __init__(self, request_fn=None):
        self.request_fn = request_fn
        self.pods = {}
        self.endpoints = {}
        self.slices = {}
        self.watch_versions = {}
        self.watch_epochs = {}
        self.terminal_seen = set()
        self.events = []
        self.last_epoch = None
        self.gap = False
        self.needs_resync = False
        self.cpu_counters = {}

    def _emit(self, kind, **fields):
        row = {"kind": kind, **fields}
        self.events.append(row)
        return row

    def mark_watch_gap(self, start_epoch, end_epoch, reason):
        if end_epoch < start_epoch:
            raise ValueError("watch gap order")
        self.gap = True
        self.needs_resync = True
        return self._emit("watch_gap", lower_epoch=start_epoch, upper_epoch=end_epoch,
                          reason=reason, transitions_censored=True)

    def _coverage(self):
        """Derive conservative per-service/target coverage from current slices."""
        groups = {}
        for row in self.slices.values():
            service = row.get("metadata", {}).get("labels", {}).get("kubernetes.io/service-name")
            for entry in row.get("endpoints", []):
                uid = (entry.get("targetRef") or {}).get("uid")
                if not service or not uid:
                    continue
                conditions = entry.get("conditions") or {}
                endpoint = {"ready": conditions.get("ready"), "serving": conditions.get("serving"),
                            "terminating": conditions.get("terminating")}
                groups.setdefault((service, uid), []).append(endpoint)
        result = {}
        for key, entries in groups.items():
            result[key] = {"service": key[0], "target_uid": key[1],
                           "slice_count": len(entries),
                           "ready": True if all(e["ready"] is True for e in entries) else
                                    False if all(e["ready"] is False for e in entries) else None,
                           "serving": True if all(e["serving"] is True for e in entries) else
                                      False if all(e["serving"] is False for e in entries) else None,
                           "terminating": True if all(e["terminating"] is True for e in entries) else
                                          False if all(e["terminating"] is False for e in entries) else None}
        return result

    def _update_coverage(self, observed_epoch, source):
        previous = self.endpoints
        current = self._coverage()
        for key, old in previous.items():
            new = current.get(key)
            for field, label in (("ready", "endpoint_ready_withdrawal_interval"),
                                 ("serving", "endpoint_serving_end_interval")):
                if old[field] is True and (new is None or new[field] is False):
                    self._emit(label, service=key[0], uid=key[1],
                               lower_epoch=old["observed_epoch"], upper_epoch=observed_epoch,
                               source=source, inferred_transition=True,
                               censored_by_watch_gap=self.gap, drain_proven=False)
        self.endpoints = {key: {**row, "observed_epoch": observed_epoch} for key, row in current.items()}

    def _terminal(self, pod):
        for population in ("app_container_statuses", "native_sidecar_init_statuses"):
            for name, status in (pod[population] or {}).items():
                terminated = status["current_terminated"]
                if terminated is None:
                    continue
                identity = (pod["uid"], population, name, status["container_id"],
                            terminated.get("finishedAt"), terminated.get("exitCode"))
                if identity in self.terminal_seen:
                    continue
                self.terminal_seen.add(identity)
                self._emit("container_end_observed", uid=pod["uid"], container=name,
                           population=population, container_id=status["container_id"],
                           finished_at=terminated.get("finishedAt"),
                           observed_epoch=pod["observed_epoch"], source_epoch=pod["source_epoch"],
                           current_state=True, previous_restart=False)

    def observe_snapshot(self, pods, endpoint_slices, observed_epoch, *,
                         pods_complete=True, slices_complete=True, source="list_resync"):
        if not math.isfinite(observed_epoch):
            raise ValueError("nonfinite observation epoch")
        if self.last_epoch is not None and observed_epoch <= self.last_epoch:
            return self._emit("stale_or_duplicate_snapshot", observed_epoch=observed_epoch,
                              last_epoch=self.last_epoch, ignored=True)
        if pods is None:
            pods_complete = False
        if endpoint_slices is None:
            slices_complete = False
        new_pods = {r["uid"]: r for r in (_pod(p, observed_epoch, self.request_fn)
                                          for p in (pods or []))}
        new_slices = {x["metadata"]["uid"]: {**x, "observed_epoch": observed_epoch}
                      for x in (endpoint_slices or [])}
        if pods_complete:
            for uid, previous in self.pods.items():
                if uid not in new_pods:
                    self._emit("pod_api_disappearance_interval", uid=uid,
                               lower_epoch=previous["observed_epoch"], upper_epoch=observed_epoch,
                               censored_by_watch_gap=self.gap,
                               container_termination_proven=False, resource_release_proven=False)
            self.pods = new_pods
            for uid, row in new_pods.items():
                self.watch_versions[("Pod", uid)] = row["resource_version"]
                self.watch_epochs[("Pod", uid)] = observed_epoch
        else:
            self._emit("pod_inventory_missing", observed_epoch=observed_epoch, source=source)
        if slices_complete:
            self.slices = new_slices
            for uid, row in new_slices.items():
                self.watch_versions[("EndpointSlice", uid)] = row["metadata"].get("resourceVersion")
                self.watch_epochs[("EndpointSlice", uid)] = observed_epoch
            self._update_coverage(observed_epoch, source)
        else:
            self._emit("endpoint_slice_missing", observed_epoch=observed_epoch,
                       source=source, withdrawal_inference_blocked=True)
        for uid, pod in new_pods.items():
            if pod["deletion_timestamp"]:
                self._emit("deletion_timestamp_observed", uid=uid,
                           deletion_timestamp=pod["deletion_timestamp"], observed_epoch=observed_epoch,
                           container_termination_proven=False)
            self._terminal(pod)
        self._emit("snapshot", observed_epoch=observed_epoch, source=source,
                   pods_complete=pods_complete, slices_complete=slices_complete,
                   pod_count=len(new_pods), endpoint_count=len(self.endpoints),
                   watch_gap_since_prior=self.gap,
                   uncertainty="source timestamp missing" if any(
                       x["source_epoch"] is None for x in new_pods.values()) else None)
        self.last_epoch = observed_epoch
        if pods_complete and slices_complete:
            self.gap = False
        self.needs_resync = not (pods_complete and slices_complete)
        return self.events[-1]

    def ingest_watch(self, kind, object_kind, obj, observed_epoch, *, source_epoch=None):
        """Accept a raw watch envelope; DELETED never implies container end.

        A disconnect requires a later complete list resync. ResourceVersion is
        opaque: equality deduplicates; ordering relies only on observation epoch.
        """
        if kind == "ERROR":
            return self.mark_watch_gap(self.last_epoch or observed_epoch, observed_epoch,
                                       "watch_error")
        if self.needs_resync:
            return self._emit("watch_event_during_gap", object_kind=object_kind,
                              observed_epoch=observed_epoch, ignored=True)
        if kind == "BOOKMARK":
            return self._emit("watch_bookmark", observed_epoch=observed_epoch,
                              resource_version=obj.get("metadata", {}).get("resourceVersion"))
        uid = obj.get("metadata", {}).get("uid")
        if not uid:
            raise ValueError("watch object UID missing")
        if object_kind not in ("Pod", "EndpointSlice"):
            raise ValueError("unsupported object kind")
        key = (object_kind, uid)
        old = self.pods.get(uid) if object_kind == "Pod" else self.slices.get(uid)
        rv = obj.get("metadata", {}).get("resourceVersion")
        if rv and rv == self.watch_versions.get(key):
            return self._emit("duplicate_watch_event", uid=uid, observed_epoch=observed_epoch,
                              resource_version=rv, ignored=True)
        if observed_epoch <= self.watch_epochs.get(key, float("-inf")) or (self.last_epoch is not None and observed_epoch < self.last_epoch):
            return self._emit("stale_watch_event", uid=uid, observed_epoch=observed_epoch,
                              last_epoch=self.last_epoch, ignored=True)
        if source_epoch is not None and source_epoch > observed_epoch:
            self._emit("timestamp_order_ambiguous", uid=uid, source_epoch=source_epoch,
                       observed_epoch=observed_epoch)
        if kind == "DELETED":
            if object_kind == "Pod":
                self.pods.pop(uid, None)
            else:
                self.slices.pop(uid, None)
                self._update_coverage(observed_epoch, "EndpointSlice_DELETED")
            self.watch_versions[key], self.watch_epochs[key] = rv, observed_epoch
            self.last_epoch = max(self.last_epoch or observed_epoch, observed_epoch)
            return self._emit("api_delete_watch_event", uid=uid, object_kind=object_kind,
                              observed_epoch=observed_epoch,
                              source_epoch=source_epoch, container_termination_proven=False,
                              resource_release_proven=False)
        if kind not in ("ADDED", "MODIFIED"):
            raise ValueError("unsupported watch event")
        if object_kind == "Pod":
            record = _pod(obj, observed_epoch, self.request_fn)
            record["source_epoch"] = source_epoch
            self.pods[uid] = record
            self._terminal(record)
        elif object_kind == "EndpointSlice":
            self.slices[uid] = {**obj, "observed_epoch": observed_epoch}
            self._update_coverage(observed_epoch, "EndpointSlice_watch")
        self.watch_versions[key], self.watch_epochs[key] = rv, observed_epoch
        self.last_epoch = max(self.last_epoch or observed_epoch, observed_epoch)
        return self._emit("watch_observation", uid=uid, object_kind=object_kind,
                          observed_epoch=observed_epoch, source_epoch=source_epoch,
                          resource_version=rv)

    def ingest_cpu_counter(self, uid, container, source_epoch, observed_epoch, seconds_total):
        """Measured CPU rate; resets remain missing, never interpreted as release."""
        if not all(map(math.isfinite, (source_epoch, observed_epoch, seconds_total))):
            raise ValueError("nonfinite CPU counter")
        key = (uid, container)
        previous = self.cpu_counters.get(key)
        if previous is not None and source_epoch <= previous[0]:
            return self._emit("cpu_counter_stale", uid=uid, container=container,
                              source_epoch=source_epoch, measured_cores=None)
        self.cpu_counters[key] = (source_epoch, seconds_total)
        if previous is None:
            return self._emit("cpu_counter_first", uid=uid, container=container,
                              source_epoch=source_epoch, observed_epoch=observed_epoch,
                              measured_cores=None)
        if seconds_total < previous[1]:
            return self._emit("cpu_counter_reset", uid=uid, container=container,
                              source_epoch=source_epoch, observed_epoch=observed_epoch,
                              measured_cores=None)
        return self._emit("cpu_measured_rate", uid=uid, container=container,
                          source_epoch=source_epoch, observed_epoch=observed_epoch,
                          measured_cores=(seconds_total - previous[1]) / (source_epoch - previous[0]),
                          resource_release_proven=False)

    def scheduler_request_occupancy(self):
        """Observed Pod-object request sum, not measured usage or release proof."""
        rows = list(self.pods.values())
        missing = [p["uid"] for p in rows if p["effective_full_pod_request"] is None]
        if missing:
            return {"cpu_cores": None, "memory_bytes": None,
                    "missing_pod_uids": missing, "source": "observed_pod_objects",
                    "resource_release_proven": False}
        return {"cpu_cores": sum(p["effective_full_pod_request"]["cpu"] for p in rows),
                "memory_bytes": sum(p["effective_full_pod_request"]["memory"] for p in rows),
                "missing_pod_uids": [], "source": "observed_pod_objects",
                "resource_release_proven": False}


def matched_start_cohort(rows, start_epoch, stop_epoch, drain_end_epoch):
    """Top-level client request start cohort, matching E24's population rule."""
    if not start_epoch < stop_epoch <= drain_end_epoch:
        raise ValueError("invalid cohort window")
    cohort = [r for r in rows if start_epoch <= float(r["t_start"]) < stop_epoch]
    ids = [r["request_id"] for r in cohort]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate request ID")
    complete = [r for r in cohort if r.get("t_end") and not r.get("censored_at")
                and float(r["t_end"]) < drain_end_epoch]
    errors = [r for r in complete if r.get("error") or not r.get("status")
              or not 0 < int(r["status"]) < 400]
    return {"starts": len(cohort), "completed": len(complete), "errors": len(errors),
            "censored_or_unresolved": len(cohort) - len(complete),
            "population": "top_level_client_operations_started_in_registered_window"}
