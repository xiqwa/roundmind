"""Set Windows architecture before bundled dependencies probe the CPU."""
import os
import sys

if sys.platform == 'win32' and not os.environ.get('PROCESSOR_ARCHITECTURE'):
    os.environ['PROCESSOR_ARCHITECTURE'] = 'AMD64'  # RoundMind.spec builds for x64.
