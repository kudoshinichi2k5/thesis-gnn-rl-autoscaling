"""No pytest needed: python -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modeling-common"))
from gatgru_measurement_adapter import (MeasurementContractError,
    MeasurementBridgeConfig, TwinMeasurementAdapter)

SERVICES = ("frontend", "cartservice", "checkoutservice")
EDGES = (("frontend", "cartservice"), ("cartservice", "checkoutservice"))
NF = ("rps_in", "rps_in_delta", "rps_per_replica", "cpu_cores", "mem_mib", "net_rx_kBps", "replicas")
EF = ("call_rate", "call_ratio", "edge_latency_p95_ms")


def data():
    # Same feature equations as forecast_data.py; intentionally different
    # original ratio so we can prove it is recomputed after conversion.
    x=np.zeros((1,2,3,len(NF)), dtype=np.float32)
    x[..., 0] = [10, 20, 4]
    x[..., 1] = [1, 2, -1]
    x[..., 2] = [10, 10, 4]
    x[..., 3] = [0.1, 0.2, 0.3]
    x[..., 4] = [100, 150, 80]
    x[..., 5] = [3, 5, 1]
    x[..., 6] = [1, 2, 1]
    e=np.zeros((1,2,2,len(EF)),dtype=np.float32)
    e[...,0] = [7, 2]
    e[...,1] = [7/10, 2/20]
    e[...,2] = [4,8]
    return x,e


class D1BridgeSafetyTests(unittest.TestCase):
    def get_adapter(self, config=None):
        return TwinMeasurementAdapter(SERVICES, EDGES, NF, EF, config)

    def test_sampled_input_preserves_real_d1_values(self):
        x,e=data()
        out,out_e=self.get_adapter().adapt(x,e,source_units='sampled')
        np.testing.assert_array_equal(out,x)
        np.testing.assert_array_equal(out_e,e)
        self.assertIsNot(out,x)

    def test_implicit_source_units_are_forbidden(self):
        x,e=data()
        with self.assertRaisesRegex(MeasurementContractError,'source_units'):
            self.get_adapter().adapt(x,e)

    def test_implicit_operational_scaling_is_forbidden(self):
        x,e=data()
        with self.assertRaisesRegex(MeasurementContractError,'source_units'):
            self.get_adapter().adapt(x,e,'operational')

    def test_factors_must_be_explicit(self):
        x,e=data()
        with self.assertRaisesRegex(MeasurementContractError,'Unverified D1 sampling'):
            self.get_adapter().adapt(x,e,'operational_diagnostic')
        with self.assertRaisesRegex(MeasurementContractError,'Unverified D1 sampling'):
            self.get_adapter(MeasurementBridgeConfig(c_op_global=.12)).adapt(x,e,'operational_diagnostic')

    def test_ratio_recomputed_to_match_d1_formula(self):
        x,e=data()
        adapter=self.get_adapter(MeasurementBridgeConfig(c_op_global=0.2,p_hop=0.1))
        xx,ee=adapter.adapt(x,e,'operational_diagnostic')
        np.testing.assert_allclose(xx[0,0,:,0],[2.0,2.0,0.4])
        np.testing.assert_allclose(xx[0,0,:,2],[2.0,1.0,0.4])
        np.testing.assert_allclose(ee[0,0,:,0],[0.7,0.2])
        np.testing.assert_allclose(ee[0,0,:,1],[0.7/2,0.2/2])
        np.testing.assert_array_equal(xx[...,3:6],x[...,3:6])
        np.testing.assert_array_equal(ee[...,2],e[...,2])
        self.assertFalse(adapter.last_provenance['training_parity_verified'])

    def test_zero_caller_rate_sets_ratio_zero(self):
        x,e=data();x[...,0,0]=0
        xx,ee=self.get_adapter(MeasurementBridgeConfig(c_op_global=.2,p_hop=.1)).adapt(x,e,'operational_diagnostic')
        np.testing.assert_array_equal(ee[...,0,1],0)

    def test_does_not_modify_arrays_and_no_double_bridging(self):
        x,e=data();bx=x.copy();be=e.copy()
        adapter=self.get_adapter(MeasurementBridgeConfig(c_op_global=.2,p_hop=.1))
        xx,ee=adapter.adapt(x,e,'operational_diagnostic')
        np.testing.assert_array_equal(x,bx)
        np.testing.assert_array_equal(e,be)
        y,f=adapter.adapt(xx,ee,'sampled')
        np.testing.assert_array_equal(y,xx)
        np.testing.assert_array_equal(f,ee)

    def test_feature_order_shape_nonfinite_rejected(self):
        x,e=data()
        a=self.get_adapter()
        with self.assertRaisesRegex(MeasurementContractError,'order mismatch'):
            a.validate_feature_order(NF[::-1],EF)
        with self.assertRaisesRegex(MeasurementContractError,'feature axis'):
            a.adapt(x[:,:,:,:-1],e,source_units='sampled')
        x[0,0,0,0]=np.nan
        with self.assertRaisesRegex(MeasurementContractError,'NaN or Inf'):
            a.adapt(x,e,source_units='sampled')

    def test_invalid_factors_rejected(self):
        for bad in (0,1.1,float('nan'),float('inf'),True):
            with self.assertRaises(MeasurementContractError):
                MeasurementBridgeConfig(c_op_global=bad)

    def test_unknown_edge_service_rejected(self):
        with self.assertRaisesRegex(MeasurementContractError,'unknown service'):
            TwinMeasurementAdapter(SERVICES, (("frontend","missing"),), NF, EF)


if __name__=='__main__':
    unittest.main()
