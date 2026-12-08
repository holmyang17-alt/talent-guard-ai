PY ?= python3
export PYTHONPATH := .

.PHONY: all data models bench demo demo-all test clean

all: data models bench

data:
	$(PY) bench/generate_resumes.py
	$(PY) bench/generate_videos.py
	$(PY) bench/generate_audio.py

models:
	$(PY) bench/train_models.py

bench:
	$(PY) bench/run_benchmark.py

demo:
	$(PY) -m tga.cli --resume bench/data/resumes/cv_007.pdf \
	    --video bench/data/videos/vid_001.mp4 \
	    --audio bench/data/audio/aud_008.wav \
	    --case-id demo-002 --json out/demo.json --md out/demo.md

demo-all:
	./demo_kit/run_all.sh

test:
	$(PY) -m pytest -q tests/

clean:
	rm -rf bench/data results/figures results/models out
