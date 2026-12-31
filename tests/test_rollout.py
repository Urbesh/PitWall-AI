import unittest
from unittest.mock import patch, call
from scripts import rollout


class Deployment(unittest.TestCase):
    def test_rollback(self):
        with patch.object(rollout, "docker", return_value="pitwall") as docker, \
                patch.object(rollout, "wait_ready", side_effect=[RuntimeError, None]) as ready:
            with self.assertRaises(RuntimeError):
                rollout.deploy("pitwall:" + "a"*40)
            self.assertEqual(docker.call_args_list[-3:], [
                call("rm", "-f", "pitwall"),
                call("rename", "pitwall-previous", "pitwall"),
                call("start", "pitwall")])
            self.assertEqual(ready.call_count, 2)

    def test_success_and_interruption(self):
        with patch.object(rollout, "docker", return_value="pitwall") as docker, \
                patch.object(rollout, "wait_ready"):
            rollout.deploy("pitwall:" + "b"*40)
            docker.assert_called_with("rm", "pitwall-previous")
            docker.reset_mock()
            docker.return_value = "pitwall-previous"
            with self.assertRaises(RuntimeError):
                rollout.deploy("pitwall:" + "b"*40)
            self.assertEqual(docker.call_count, 1)
