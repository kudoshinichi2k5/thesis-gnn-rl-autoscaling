# Missing or uncertain evidence

- D1 as-executed source: **RECOVERED** by SHA. D1 actual Pod UID/owner/node, deletionTimestamp, EndpointSlice ready/serving/terminating, app and native-Istio container end, physical resource release and request drain: **NOT_AVAILABLE** in the D1 collector schema. Deployment `total` and `ready` cannot substitute.
- D1 VALID/CONTROL start/stop receipts: **NOT_AVAILABLE** in the 11 run directories of the R32 archive or corresponding local copies. `driver_started.json` exists for all 11 but is not a start/stop receipt.
- D1 snapshot source timestamp and exact kubectl observation latency: **NOT_AVAILABLE**. Journal epoch is written after `kubectl get deployments`; actual gaps are measured from journal epochs.
- Continuous v5 frontend DOWN: Pod/EndpointSlice disappearance is observed only between adjacent samples. A deletion timestamp, endpoint draining transition, current app or native sidecar `finishedAt`, and exact resource release time: **NOT_AVAILABLE**. Presence of old `lastState.terminated` values must not be mistaken for this intervention.
- D3 recommendation rollback and R31 frontend rollback: no verified current container end or EndpointSlice drain transition in the cited telemetry. R31 Pod disappearance/restore does not independently certify sidecar termination.
- Other five services (adservice, checkoutservice, emailservice, paymentservice, shippingservice): no isolated scheduled UP+1 or DOWN-1 with complete physical lifecycle and aligned client response in scoped historical evidence. No raw event is reconstructed.
- Client `in_flight.csv` is only the owned load generator's in-flight operations, not a cluster-wide queue or all service work.
- Sealed D1 TEST was not opened. This audit does not modify E79 or the RL environment.
