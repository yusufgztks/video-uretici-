import glob
import re
import subprocess
import sys

files = glob.glob("render_v*.py")
files.sort(key=lambda f: int(re.search(r"render_v(\d+)", f).group(1)))
print("Motor:", files[-1])
sys.exit(subprocess.call([sys.executable, files[-1]]))
