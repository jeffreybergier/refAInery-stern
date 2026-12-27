import unittest
from ipaddress import IPv4Address, IPv4Network
from unittest.mock import MagicMock, patch

import stern


VIP = str(IPv4Address(0xC000020B))
NETWORK = str(IPv4Network((0xC6336400, 24)))
VALUES = dict(connection='test', login='client', child='link', reqid=7,
              address=VIP, network=NETWORK)


def snapshot():
    child = {'name': b'link', 'reqid': b'7', 'state': b'INSTALLED',
             'protocol': b'ESP', 'mode': b'TUNNEL',
             'remote-ts': [(VIP + '/32').encode()], 'local-ts': [NETWORK.encode()]}
    return {'test': {'state': b'ESTABLISHED', 'version': b'1',
                     'remote-xauth-id': b'client', 'remote-vips': [VIP.encode()],
                     'child-sas': {'link-8': child}}}


class Lifecycle(unittest.TestCase):
    def setUp(self):
        self.binding = stern.Binding(**VALUES)
        self.controller = stern.Controller('test', self.binding)

    def test_configuration(self):
        for field, value in [('address', 'bad'), ('network', 'invalid'), ('reqid', 0),
                             ('reqid', True), ('login', ''), ('child', '../other')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                stern.Binding(**{**VALUES, field: value})
        for name in ['../other', 'bad@unit', '--help', '', 'a/b']:
            with self.assertRaises(ValueError):
                stern.Controller(name, self.binding)

    def test_start_stop_and_recovery(self):
        step = self.controller.action
        self.assertEqual(step([], 'active', 0), 'stop')
        self.assertIsNone(step([], 'inactive', 1))
        self.assertEqual(step([snapshot()], 'inactive', 2), 'start')
        self.assertIsNone(step([snapshot()], 'active', 3))
        self.assertIsNone(step([], 'active', 4))
        self.assertIsNone(step([snapshot()], 'active', 5))
        self.assertIsNone(step([], 'active', 11))
        self.assertEqual(step([], 'active', 20), 'stop')
        self.assertEqual(step([snapshot()], 'failed', 21), 'start')
        self.assertIsNone(step([snapshot()], 'activating', 22))

    def test_rekey_and_unrelated_connections(self):
        entry = snapshot()
        children = entry['test']['child-sas']
        children['link-7'] = dict(children['link-8'], state=b'REKEYING')
        self.assertEqual(self.controller.action([{'other': {}}, entry], 'inactive', 0), 'start')
        children['link-8']['state'] = b'REKEYING'
        self.assertIsNone(self.controller.action([entry], 'active', 1))
        self.assertIsNone(self.controller.action([entry], 'inactive', 2))

    def test_conflicts_stop_immediately(self):
        for section, field, bad in [('ike', 'remote-xauth-id', b'other'),
                                    ('ike', 'remote-vips', []), ('ike', 'version', b'2'),
                                    ('child', 'reqid', b'8'), ('child', 'name', b'other'),
                                    ('child', 'mode', b'TRANSPORT'), ('child', 'protocol', b'AH'),
                                    ('child', 'remote-ts', [b'any']), ('child', 'local-ts', [])]:
            with self.subTest(field=field):
                self.controller.action([snapshot()], 'active', 0)
                entry = snapshot()
                ike = entry['test']
                target = ike if section == 'ike' else ike['child-sas']['link-8']
                target[field] = bad
                self.assertEqual(self.controller.action([entry], 'active', 1), 'stop')
                self.assertIsNone(self.controller.action([entry], 'inactive', 2))
        for conflict in [snapshot(), {'other': snapshot()['test']}]:
            self.assertEqual(self.controller.action([snapshot(), conflict], 'active', 3), 'stop')

    def test_no_ike_only_start(self):
        entry = snapshot()
        entry['test']['child-sas'] = {}
        self.assertIsNone(self.controller.action([entry], 'inactive', 1))
        entry = snapshot()
        entry['test']['state'] = b'CONNECTING'
        self.assertIsNone(self.controller.action([entry], 'inactive', 1))

    def test_event_stream_and_timer_use_fresh_snapshots(self):
        vici = MagicMock()
        query, events = MagicMock(), MagicMock()
        vici.Session.side_effect = [query, events]
        events.listen.return_value = [(b'child-updown', snapshot()), (None, None)]
        query.list_sas.side_effect = [[snapshot()], [], []]
        with patch.dict('sys.modules', vici=vici), patch('stern.connect'), \
             patch('stern.signal.alarm'), patch('stern.time.monotonic', side_effect=[0, 1, 10]), \
             patch('stern.systemctl', side_effect=['inactive', '', 'active', 'active', '']) as ctl:
            stern.run(self.controller, False)
        self.assertEqual([c.args[0] for c in ctl.call_args_list],
                         ['show', 'start', 'show', 'show', 'stop'])

    def test_partial_start_cannot_authorize_a_missing_node(self):
        self.assertIsNone(self.controller.action([], 'inactive', 0))
        self.assertEqual(self.controller.action([], 'activating', 1), 'stop')

    @patch('stern.systemctl')
    def test_only_the_bound_unit_is_managed(self, ctl):
        ctl.return_value = 'inactive'
        self.controller.reconcile([snapshot()])
        ctl.assert_called_with('start', 'stern@test.service')
        ctl.reset_mock()
        self.controller.reconcile([snapshot()], readonly=True)
        self.assertEqual(ctl.call_count, 1)
        self.assertEqual(ctl.call_args.args[0], 'show')
