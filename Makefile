PY ?= python
N ?= 5
SEED ?= 7

.PHONY: install setup seed run replay validate unit integration all

install:            ## install pinned dependencies
	$(PY) -m pip install -r requirements.txt

setup:              ## clone click 8.5.1, build pinned image, verify baseline test-suite
	$(PY) -m factory setup

seed:               ## validate the hand-written reference task end-to-end
	$(PY) -m factory seed

run:                ## generate N validated tasks (needs OPENAI_API_KEY: free Gemini key)
	$(PY) -m factory run --n $(N) --seed $(SEED)

replay:             ## regenerate the same tasks from the committed LLM cache (no key)
	$(PY) -m factory run --n $(N) --seed $(SEED) --replay

validate:           ## official Harbor nop/oracle matrix on every generated task
	$(PY) -m factory validate outputs/tasks/*

unit:               ## fast unit tests (no Docker, no LLM)
	$(PY) -m pytest -q tests/test_factory_units.py

integration:        ## full pipeline with a scripted LLM (Docker, no key)
	CTF_INTEGRATION=1 $(PY) -m pytest -q tests/test_pipeline_offline.py

all: setup seed run validate
