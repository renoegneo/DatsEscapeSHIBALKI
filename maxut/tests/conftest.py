import sys
from pathlib import Path

# Корень репозитория, чтобы тесты видели папку timur
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))