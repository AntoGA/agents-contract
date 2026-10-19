import os, sys, unittest
os.environ["INVOICE_ENV"] = "test"
sys.exit(0 if unittest.main(module=None, argv=["x", "discover", "-s", "tests", "-t", "."], exit=False).result.wasSuccessful() else 1)
