"""`python -m sentinel_console` from the source directory: the same as sentinel_client.py."""
import runpy

if __name__ == "__main__":
    runpy.run_module("sentinel_client", run_name="__main__", alter_sys=True)
