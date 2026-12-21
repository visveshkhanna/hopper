#!/usr/bin/env bash
# Prepare a pinned public suite for one benchmark mode.
#
#   bench/suite.sh <sympy|sklearn> <static|queue> <dir> [hopper-ref]
#
# Static installs the real pytest-split, so the baseline is what projects use
# today, not Hopper's copy of it. Queue installs pytest-hopper from this
# repository at the given ref. Never both: each side runs with its own plugin.
set -euo pipefail

suite=$1 mode=$2 dir=$3 ref=${4:-main}

case $mode in
  static) plugin=pytest-split==0.11.0 ;;
  queue) plugin="pytest-hopper @ git+https://github.com/visveshkhanna/hopper@${ref}#subdirectory=packages/pytest-hopper" ;;
  *)
    echo "unknown mode: $mode" >&2
    exit 2
    ;;
esac

case $suite in
  sympy)
    git clone --quiet --depth 1 --branch sympy-1.14.0 https://github.com/sympy/sympy "$dir"
    deps=(-e . hypothesis==6.177.1)
    ;;
  sklearn)
    # The tests ship in the wheel, so there is nothing to compile.
    mkdir -p "$dir"
    touch "$dir/pytest.ini"
    deps=(scikit-learn==1.10.0 numpy==2.5.5 scipy==1.18.1)
    ;;
  *)
    echo "unknown suite: $suite" >&2
    exit 2
    ;;
esac

cd "$dir"
uv venv --quiet --python 3.12
uv pip install --quiet --python .venv/bin/python "${deps[@]}" pytest==9.2.0 "$plugin"
uv pip freeze --python .venv/bin/python
