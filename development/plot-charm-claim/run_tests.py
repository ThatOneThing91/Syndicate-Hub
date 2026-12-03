"""Run the draft controller in Luau without Roblox or a live service."""
from pathlib import Path
import subprocess
import sys
import tempfile

folder=Path(__file__).resolve().parent
controller=(folder/'Controller.lua').read_text()
tests=(folder/'test_controller.luau').read_text()
with tempfile.TemporaryDirectory() as directory:
    script=Path(directory)/'charm_claim_tests.luau'
    script.write_text('local Controller=(function()\n'+controller+'\nend)()\n'+tests)
    subprocess.run([sys.argv[1],str(script)],check=True)
