DOCTYPE = RTN
DOCNUMBER = 115
DOCNAME = $(DOCTYPE)-$(DOCNUMBER)
# Directory for the flattened submission version made by 'make flat'
FLATDIR = forAAS
# Directories whose contents (e.g. figures) are copied flat into $(FLATDIR).
# Reference figures without the directory prefix and add ./ and ./figures/
# to \graphicspath in the .tex file so both builds find them.
SUBDIRS = figures
# Command used to build the paper inside $(FLATDIR)
FLATBUILD = latexmk -bibtex -xelatex -f $(DOCNAME) && \
	makeglossaries $(DOCNAME) && \
	latexmk -bibtex -xelatex -f $(DOCNAME)
# lsst-texmf bibliographies searched for the citations used in the paper
TEXMFBIBS = lsst.bib lsst-dm.bib refs_ads.bib refs.bib books.bib ivoa.bib

# Google sheet behind the author signup form, used by 'make authors.yaml' and
# .github/workflows/authorsupdate.yaml - see "I want a paper signup sheet" in
# lsst-texmf/docs/authordb.rst. AUTHOR_SHEET_ID is the long id in the sheet URL,
# AUTHOR_SHEET_RANGE the tab!range and AUTHOR_ID_COL the 0-based column of the
# AuthorID (column E is 4).
AUTHOR_SHEET_ID = 1CGxjpPuyNJ_gXRHTvkEF0qeI0XedQ-GQgbmyzWFLSUE
AUTHOR_SHEET_RANGE = RTN-115!A2:E1000
AUTHOR_ID_COL = 4

tex = $(filter-out $(wildcard *aglossary.tex) , $(wildcard sections/*.tex) $(wildcard *.tex) )

GITVERSION := $(shell git log -1 --date=short --pretty=%h)
GITDATE := $(shell git log -1 --date=short --pretty=%ad)
GITSTATUS := $(shell git status --porcelain)
ifneq "$(GITSTATUS)" ""
	GITDIRTY = -dirty
endif

export TEXMFHOME ?= lsst-texmf/texmf
# Absolute path so the helper scripts still work after cd $(FLATDIR)
TEXMFABS := $(abspath $(TEXMFHOME))

UV_RUN = uv run

$(DOCNAME).pdf: $(tex) local.bib authors.tex aglossary.tex parameters_static.tex
	latexmk -bibtex -xelatex -f $(DOCNAME)
	makeglossaries $(DOCNAME)
	latexmk -bibtex -xelatex -f $(DOCNAME)

authors.tex: authors.yaml
	$(UV_RUN) python $(TEXMFHOME)/../bin/db2authors.py > authors.tex

parameters_static.tex: data/static_parameters.yaml
	$(UV_RUN) python bin/dp2_parameters.py --static-only

aglossary.tex: $(tex) myglossarydefs.csv
	$(UV_RUN) python $(TEXMFHOME)/../bin/generateAcronyms.py -n -t"Sci DM" -g $(tex)

.PHONY: clean
clean:
	latexmk -c
	rm -f $(DOCNAME).bbl
	rm -f $(DOCNAME).gls
	rm -f $(DOCNAME).pdf
	rm -f meta.tex
	rm -f authors.tex authors.txt authors.csv
	rm -f parameters_static.tex
	rm -rf $(FLATDIR) lander

# Author list in arXiv format - paste into the arXiv submission form
authors.txt: authors.yaml
	$(UV_RUN) python $(TEXMFHOME)/../bin/db2authors.py -m arxiv > authors.txt

# Author list in the AAS CSV format for upload to the AAS submission system
authors.csv: authors.yaml
	$(UV_RUN) python $(TEXMFHOME)/../bin/db2authors.py -m aascsv > authors.csv

# Rebuild authors.yaml from the author signup form (needs client_secret.json and
# token.pickle). --builder puts the Rubin builder paper as first author.
# Called by the GitHub action, which installs the dependencies and removes
# authors.yaml first so it is always rebuilt.
authors.yaml:
	@if [ "$(AUTHOR_SHEET_ID)" = "SET_ME" ]; then \
		echo "Set AUTHOR_SHEET_ID in the Makefile to use the author signup form"; \
		exit 1; \
	fi
	python $(TEXMFHOME)/../bin/makeAuthorListsFromGoogle.py --builder --signup $(AUTHOR_ID_COL) -p $(AUTHOR_SHEET_ID) "$(AUTHOR_SHEET_RANGE)"

# As authors.yaml but skip the number of form rows given in skip.count
.PHONY: skip
skip:
	python $(TEXMFHOME)/../bin/makeAuthorListsFromGoogle.py --skip `cat skip.count` --builder --signup $(AUTHOR_ID_COL) -p $(AUTHOR_SHEET_ID) "$(AUTHOR_SHEET_RANGE)"

# Flatten the paper into $(FLATDIR) for journal or arXiv submission:
# one .tex file with all \input files expanded, a bibliography holding only
# the entries cited, plus the class, style and figure files needed to build it.
.PHONY: flat
flat: $(DOCNAME).pdf
	mkdir -p $(FLATDIR)
	latexpand --keep-comments -o $(FLATDIR)/$(DOCNAME).tex $(DOCNAME).tex
	# comment-free copy so commented-out \cite commands are not looked up
	latexpand -o $(FLATDIR)/nocomments.tex $(DOCNAME).tex
	@for dir in $(SUBDIRS); do \
		if [ -d "$$dir" ] && [ -n "$$(ls -A $$dir 2>/dev/null)" ]; then \
			cp $$dir/* $(FLATDIR); \
			echo "  Copied $$dir"; \
		fi; \
	done
	cp $(wildcard *.cls *.sty *.bst *.png *.jpg *.eps) *.bib $(FLATDIR)
	cd $(FLATDIR) && \
	$(UV_RUN) python $(TEXMFABS)/../bin/extract_citations.py nocomments.tex -b $(addprefix $(TEXMFABS)/bibtex/bib/,$(TEXMFBIBS)) local.bib && \
	perl -pi -e 's/\\bibliography\{[^}]*\}/\\bibliography{allcitations}/' $(DOCNAME).tex && \
	$(FLATBUILD) && \
	latexmk -c && \
	rm -f *.gls *.glg *.glo *.ist *.xdv *.dvi *.bib nocomments.tex && \
	rm -f README.txt && \
	echo "Flat files in $(FLATDIR)."

.PHONY: deps
deps:
	pip install uv
	uv pip install -r lsst-texmf/requirements.txt
	uv pip install -r requirements.txt

SCRIPTS_DIR = scripts
PYTHON_SCRIPTS = $(wildcard $(SCRIPTS_DIR)/*.py)

.PHONY: scripts
scripts:
	@echo "Running Python scripts..."
	@for script in $(PYTHON_SCRIPTS); do \
		$(UV_RUN) python $$script; \
	done

# lander (landing page upload) runs in its own virtual environment because it
# needs old versions of setuptools and six; used by the GitHub action.
.PHONY: lander
lander:
	uv venv --clear lander
	. lander/bin/activate && \
	uv pip install --python lander/bin/python -r requirements-lander.txt && \
	lander --upload --pdf $(DOCNAME).pdf --ltd-product rtn-115 --title "The Vera C. Rubin Observatory Data Preview 2" --handle "$(DOCNAME)" --lsstdoc "$(DOCNAME).tex"

.FORCE:
