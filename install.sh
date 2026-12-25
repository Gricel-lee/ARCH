#!/usr/bin/env bash
# Install ARCH (planner + adaptation) in one go.
#
# Linux, macOS and Windows. On Windows, run it in WSL (recommended: EvoChecker's PRISM libraries
# exist for Linux and macOS only) or in Git Bash (everything but the Pareto front works).
#
# From the ARCH folder:
#     ./install.sh             EvoChecker submodule, Python environment .venv, both packages
#     ./install.sh --system    first install missing Git, Python and Java with the system package
#                              manager (apt, dnf, brew or winget; may ask for your password)
#     ./install.sh --test      then run the tests of both packages
#     ./install.sh --docker    build the Docker images of both apps instead of a Python environment
#
# Options can be combined, e.g. ./install.sh --system --test

set -euo pipefail
cd "$(dirname "$0")"

SYSTEM=0
TEST=0
DOCKER=0
for arg in "$@"; do
    case "$arg" in
        --system) SYSTEM=1 ;;
        --test) TEST=1 ;;
        --docker) DOCKER=1 ;;
        -h | --help) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Unknown option: $arg (see ./install.sh --help)"; exit 1 ;;
    esac
done

EVOCHECKER_DIR="ARCH_planner/apps/EvoChecker"
EVOCHECKER_URL="https://github.com/gerasimou/EvoChecker.git"
EVOCHECKER_BRANCH="evoCheckerJar"

step() { printf '\n==> %s\n' "$1"; }
fail() { printf '\nERROR: %s\n' "$1" >&2; exit 1; }
has() { command -v "$1" >/dev/null 2>&1; }

# --- Operating system -------------------------------------------------------------------------------
case "$(uname -s)" in
    Linux*) OS=linux; grep -qi microsoft /proc/version 2>/dev/null && OS_NAME="Linux (WSL)" || OS_NAME="Linux" ;;
    Darwin*) OS=macos; OS_NAME="macOS" ;;
    MINGW* | MSYS* | CYGWIN*) OS=windows; OS_NAME="Windows (Git Bash)" ;;
    *) fail "Unsupported system: $(uname -s)" ;;
esac
echo "ARCH installation on $OS_NAME"

# --- System packages (--system) ---------------------------------------------------------------------
install_system_packages() {
    step "Installing Git, Python and Java with the system package manager"
    case "$OS" in
        linux)
            if has apt-get; then
                sudo apt-get update
                sudo apt-get install -y git python3 python3-venv python3-pip openjdk-17-jre-headless
            elif has dnf; then
                sudo dnf install -y git python3 python3-pip java-17-openjdk-headless
            else
                fail "No apt-get or dnf: install Git, Python 3.11+ and Java 11+ yourself"
            fi
            ;;
        macos)
            has brew || fail "Homebrew is needed: see https://brew.sh"
            brew install git python@3.12 openjdk@17
            # make brew's Java visible to the java command of macOS
            sudo ln -sfn "$(brew --prefix)/opt/openjdk@17/libexec/openjdk.jdk" /Library/Java/JavaVirtualMachines/openjdk-17.jdk
            ;;
        windows)
            has winget || fail "winget is needed (Windows 10/11 App Installer)"
            winget install -e --id Git.Git --accept-source-agreements --accept-package-agreements || true
            winget install -e --id Python.Python.3.12 --accept-source-agreements --accept-package-agreements || true
            winget install -e --id EclipseAdoptium.Temurin.17.JRE --accept-source-agreements --accept-package-agreements || true
            echo "Open a new Git Bash so that the new programs are on the PATH, then run ./install.sh again."
            exit 0
            ;;
    esac
}
[ "$SYSTEM" = 1 ] && install_system_packages

# --- EvoChecker (git submodule) ----------------------------------------------------------------------
step "EvoChecker ($EVOCHECKER_DIR, branch $EVOCHECKER_BRANCH)"
if [ ! -f "$EVOCHECKER_DIR/EvoChecker-1.1.0.jar" ]; then
    has git || fail "Git is needed to fetch EvoChecker (or run ./install.sh --system)"
    if [ -d .git ]; then
        git submodule update --init "$EVOCHECKER_DIR"
    else
        # downloaded as a zip: no git repository, so clone the branch directly
        rm -rf "$EVOCHECKER_DIR"
        git clone --depth 1 -b "$EVOCHECKER_BRANCH" "$EVOCHECKER_URL" "$EVOCHECKER_DIR"
    fi
fi
[ -f "$EVOCHECKER_DIR/EvoChecker-1.1.0.jar" ] || fail "EvoChecker-1.1.0.jar is missing in $EVOCHECKER_DIR"
# On macOS the planner uses libs/runtime-amd64, which EvoChecker does not ship: copy the macOS (arm64)
# PRISM libraries of ARCH_planner/apps/runtime-amd64 there
if [ "$OS" = macos ] && [ ! -d "$EVOCHECKER_DIR/libs/runtime-amd64" ]; then
    cp -R ARCH_planner/apps/runtime-amd64 "$EVOCHECKER_DIR/libs/runtime-amd64"
    echo "macOS PRISM libraries copied to $EVOCHECKER_DIR/libs/runtime-amd64"
fi
echo "ok"

# --- Docker (--docker) -------------------------------------------------------------------------------
if [ "$DOCKER" = 1 ]; then
    step "Building the Docker images (planner and adaptation)"
    has docker || fail "Docker is needed: see the README (Installation > With Docker)"
    docker compose build
    printf '\nDone. Start both apps with:  docker compose up\n'
    printf 'Planner UI: http://localhost:8000/   Adaptation API: http://localhost:8001/docs\n'
    exit 0
fi

# --- Python 3.11 or later ------------------------------------------------------------------------------
step "Python 3.11 or later"
PYTHON=""
for candidate in python3.13 python3.12 python3.11 python3 python "py -3"; do
    # shellcheck disable=SC2086
    if $candidate -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
        PYTHON="$candidate"
        break
    fi
done
[ -n "$PYTHON" ] || fail "Python 3.11 or later not found (or run ./install.sh --system)"
# shellcheck disable=SC2086
echo "$($PYTHON --version) ($PYTHON)"

# --- Java 11 or later (EvoChecker) ------------------------------------------------------------------------
step "Java 11 or later (for EvoChecker)"
if has java; then
    JAVA_MAJOR=$(java -version 2>&1 | sed -n 's/.*version "\([0-9]*\)[.\"].*/\1/p' | head -1)
    [ "${JAVA_MAJOR:-0}" = 1 ] && JAVA_MAJOR=8  # "1.8.0" is Java 8
    if [ "${JAVA_MAJOR:-0}" -ge 11 ]; then
        echo "Java $JAVA_MAJOR"
    else
        echo "WARNING: Java ${JAVA_MAJOR:-?} is too old: the Pareto front (EvoChecker) needs Java 11 or later"
    fi
else
    echo "WARNING: Java not found: plans work, but the Pareto front (EvoChecker) needs Java 11 or later"
    echo "         (install it, or run ./install.sh --system)"
fi
[ "$OS" = windows ] && echo "WARNING: EvoChecker's PRISM libraries do not exist for Windows: use WSL for the Pareto front"

# --- Python environment and packages ------------------------------------------------------------------
step "Python environment .venv with arch_plan and arch_plan_adaptation"
# shellcheck disable=SC2086
[ -d .venv ] || $PYTHON -m venv .venv
if [ -x .venv/bin/python ]; then VENV_PYTHON=.venv/bin/python; ACTIVATE=".venv/bin/activate"
else VENV_PYTHON=.venv/Scripts/python.exe; ACTIVATE=".venv/Scripts/activate"; fi
"$VENV_PYTHON" -m pip install --upgrade pip
"$VENV_PYTHON" -m pip install -e "ARCH_planner[dev,ui,notebook]" -e "ARCH_adaptation[dev]"

# --- Tests (--test) ----------------------------------------------------------------------------------
if [ "$TEST" = 1 ]; then
    step "Tests of both packages"
    "$VENV_PYTHON" -m pytest -q
fi

cat <<EOF

Done. Activate the environment, then start the planner and the adaptation app (two terminals):

    source $ACTIVATE
    python -m arch_plan.api --data-dir data --port 8000
    python -m arch_plan_adaptation --data-dir data --planner-url http://127.0.0.1:8000 --port 8001

Planner UI: http://127.0.0.1:8000/   Adaptation API: http://127.0.0.1:8001/docs
Full example: run_arch.ipynb
EOF
