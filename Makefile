PYTHON ?= python3

.PHONY: all check build install run test verify clean re

all: check test

check:
	$(PYTHON) -c "from pathlib import Path; files = [*Path('src').rglob('*.py'), *Path('tests').rglob('*.py'), *Path('verif/scripts').rglob('*.py')]; [compile(path.read_text(encoding='utf-8'), str(path), 'exec') for path in files]"

install:
	$(PYTHON) -m pip install -e .

build: check test

run:
	$(PYTHON) -m src.main

test:
	$(PYTHON) -m unittest discover -s tests -v
	$(PYTHON) verif/scripts/verify_hito1.py
	$(PYTHON) verif/scripts/verify_hito3.py

verify: check test

clean:
	$(PYTHON) -c "import pathlib, shutil; [shutil.rmtree(path) for root in ('src', 'tests', 'verif/scripts') for path in pathlib.Path(root).rglob('__pycache__') if path.is_dir()]; [shutil.rmtree(path) for path in (pathlib.Path('build'), pathlib.Path('dist'), *pathlib.Path('.').glob('*.egg-info')) if path.is_dir()]"

re: clean all
