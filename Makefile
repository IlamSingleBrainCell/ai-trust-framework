.PHONY: test check demo serve
test:
	python -m unittest discover -s tests -v
check:
	python -m aitrust check
demo:
	python -m aitrust ask "How long are returns accepted?"
serve:
	python -m aitrust serve
