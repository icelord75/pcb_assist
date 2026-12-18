import unittest
import pcbnew as k
from freeze import capture
from reroute4 import prepare, verify_locks, existing_pour


class RerouteTest(unittest.TestCase):
    def setUp(self):
        self.b=k.BOARD()
        self.b.SetCopperLayerCount(4)
        net=k.NETINFO_ITEM(self.b,'GND')
        self.b.Add(net)
        self.frozen=capture(self.b,[])
        for locked in (True,False):
            t=k.PCB_TRACK(self.b)
            t.SetNet(net)
            t.SetLocked(locked)
            t.SetEnd(k.VECTOR2I(1000000,1000000))
            self.b.Add(t)

    def test_requires_opt_in_and_known_locks(self):
        for partial,allow in [(['GND'],False),([],True)]:
            with self.assertRaises(ValueError):
                prepare(self.b,{'partial':partial},self.frozen,allow)
            self.assertEqual(len(self.b.GetTracks()),2)

    def test_lock_survives_and_changes_detected(self):
        expected=prepare(self.b,{'partial':['GND']},self.frozen,True)
        self.assertEqual(len(self.b.GetTracks()),1)
        verify_locks(self.b,expected)
        next(iter(self.b.GetTracks())).SetLocked(False)
        with self.assertRaises(ValueError):
            verify_locks(self.b,expected)

    def test_pour(self):
        zone=k.ZONE(self.b)
        zone.SetLayer(k.In1_Cu)
        zone.SetNet(self.b.FindNet('GND'))
        self.b.Add(zone)
        self.assertTrue(existing_pour(self.b,dict(layer='In1.Cu',net='GND')))
        self.assertFalse(existing_pour(self.b,dict(layer='In2.Cu',net='GND')))
