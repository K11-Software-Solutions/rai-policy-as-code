.PHONY: install test demo

install:
	pip install -r requirements.txt pytest

test:
	python -m pytest tests/ -q

demo:
	-python -m rai_policy check --root examples/demo-app --policy examples/demo-app/rai-policy.yml \
		--changed-files examples/demo-app/changed-files.txt
