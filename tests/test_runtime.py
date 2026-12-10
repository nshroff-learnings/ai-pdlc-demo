import unittest, argparse, shutil
from run import run, ROOT, load
class RuntimeTest(unittest.TestCase):
    def test_happy_path(self):
        folder=run(argparse.Namespace(mode='mock',request=str(ROOT/'examples/request.json'),auto_approve=True))
        try:
            state=load(folder/'state.json')
            self.assertEqual(state['status'],'completed')
            self.assertEqual(len(state['completed']),5)
            self.assertTrue((folder/'terraform/main.tf').exists())
        finally:
            shutil.rmtree(folder)
