# shellcheck shell=bash
# The gh fake's file store (#280). The store is a directory, named by
# ORCH_GH_FAKE_STORE, so what one process wrote is there for the next. The
# Python package's fake, orch/gh_fake.py's FakeGh, answers every adapter
# operation from it and its FakeStore seeds it; the operation names the
# failure files take are the adapter's (adapter_*). The store's layout is
# stated once, in orch.gh_fake's module docstring. This file holds no code:
# the bash fake's operations went with the bash gh adapter.
