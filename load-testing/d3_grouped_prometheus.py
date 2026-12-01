"""Bounded four-query Prometheus collector for D3, preserving Pod labels.

An empty result means missing series, never zero resource usage. Nothing here
claims GAT-GRU observation parity or Jaeger sampling correction.
"""
from __future__ import annotations
import json
from typing import Any,Mapping
from urllib.parse import quote
from urllib.request import urlopen

SERVICES=(
    'adservice','cartservice','checkoutservice','currencyservice','emailservice',
    'frontend','paymentservice','productcatalogservice','recommendationservice',
    'shippingservice','redis-cart',
)

class GroupedPrometheusTelemetryCollector:
    def __init__(self,base_url:str,namespace:str,timeout:float=1.0):
        self.base_url=base_url.rstrip('/')
        self.namespace=namespace
        self.timeout=timeout
    def _query(self,q:str)->list[dict[str,Any]]:
        url=self.base_url+'/api/v1/query?query='+quote(q)
        with urlopen(url,timeout=self.timeout) as resp:
            result=json.loads(resp.read().decode('utf-8'))
        if result.get('status')!='success':
            raise ValueError('Prometheus status != success')
        data=result.get('data',{}).get('result')
        if not isinstance(data,list):
            raise ValueError('Prometheus result is not a vector')
        return data
    def __call__(self,clock:Mapping[str,Any])->dict[str,Any]:
        exp='|'.join(SERVICES)
        ns=self.namespace
        queries={
            'cpu_cores':f'sum by (pod) (rate(container_cpu_usage_seconds_total{{namespace="{ns}",pod=~"({exp})-.*",container!="",container!="POD"}}[1m]))',
            'mem_bytes':f'sum by (pod) (container_memory_working_set_bytes{{namespace="{ns}",pod=~"({exp})-.*",container!="",container!="POD"}})',
            'net_rx_bps':f'sum by (pod) (rate(container_network_receive_bytes_total{{namespace="{ns}",pod=~"({exp})-.*",interface!="lo"}}[1m]))',
            'net_tx_bps':f'sum by (pod) (rate(container_network_transmit_bytes_total{{namespace="{ns}",pod=~"({exp})-.*",interface!="lo"}}[1m]))',
        }
        data={s:{k:None for k in queries} for s in SERVICES}
        errors={}
        for metric,q in queries.items():
            try:
                series=self._query(q)
            except Exception as exc:
                errors[metric]=f'{type(exc).__name__}:{exc}'
                continue
            for service in SERVICES:
                vals=[v for v in series if
                      isinstance(v,dict) and
                      str(v.get('metric',{}).get('pod','')).startswith(service+'-')]
                if vals:
                    data[service][metric]=vals
        return {
            'source':'prometheus','query_semantics':'grouped_per_pod',
            'query_count':len(queries),'services':list(SERVICES),
            'units':{'cpu_cores':'cores','mem_bytes':'bytes',
                     'net_rx_bps':'bytes_per_second','net_tx_bps':'bytes_per_second'},
            'metrics':data,
            'missingness':{s:{m:(val is None) for m,val in metrics.items()}
                           for s,metrics in data.items()},
            'errors':errors,'captured_at':dict(clock),'forecast_parity_claim':False,
        }
