"""Run the draft controller in Luau without Roblox or a live service."""
from pathlib import Path
import subprocess
import sys
import tempfile

folder=Path(__file__).resolve().parent
with tempfile.TemporaryDirectory() as directory:
    for module,test in [('Controller','test_controller.luau'),('StatusGate','test_status_gate.luau')]:
        controller=(folder/(module+'.lua')).read_text()
        tests=(folder/test).read_text()
        script=Path(directory)/(module+'_tests.luau')
        script.write_text('local '+module+'=(function()\n'+controller+'\nend)()\n'+tests)
        subprocess.run([sys.argv[1],str(script)],check=True)
