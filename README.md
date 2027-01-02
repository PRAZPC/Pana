# Pana · Reader 1.2 preview

Pana is a single-user patient portal for exploring a supplied set of ten synthetic medical PDFs. You can ask questions, check the original wording, keep personal notes and prepare questions for a doctor. After setup, the records, web interface and language model all run locally on your laptop.

> **Preview branch** — The commands below check out `feat/reader-grounded-conversations`. To explore the interface without the document archive, run `python start.py --demo` after setup. This uses a separate stationery notebook.

## Features

- Ask a question, follow up in the same conversation, switch topics or compare visits.
- Inspect which parts of a narrative answer came from Qwen and which came from the application.
- Expand quoted passages and open the source page or original PDF.
- See which details are missing and when a decision needs a doctor.
- Add and edit personal history, shown separately from document evidence.
- Save, revise and print selected questions for your next visit.

## How It Works

During import, Pana checks each PDF against the supplied [position map](config/anchors.json). It extracts text with pypdf and verifies the page hashes and character offsets that identify each reviewed passage. SQLite stores the original PDFs, extracted text and passage locations.

The supplied map covers 53 reviewed passages. Reader can also search the extracted pages beyond those locations. It reconstructs rows and sections, keeps references to the page text and rechecks the cited sources before returning an answer. A citation lets you inspect the original context. It does not guarantee that the response is relevant or complete.

1. **Find the evidence.** Reader combines word matches, dates and section information with a local MiniLM embedding model. It compares 384-dimensional vectors in an in-memory SQLite index. The index is rebuilt as needed and is separate from your saved notebook.
2. **Interpret the conversation.** The browser sends up to 24 recent questions and their source identifiers. Reader looks up the current evidence again. Previous generated answers do not become facts. Select **New question** to start a separate thread.
3. **Write and check the answer.** Qwen can select evidence and compose sentences. For short observations, Reader limits the first draft’s vocabulary to words from each passage and a small set of grammatical alternatives. Qwen can connect two related observations. Reader checks each clause against its own source, including numbers, time, attribution and negation. If a draft fails, Reader can request one independent generation from the evidence. Unsupported wording is replaced with record-based text or an uncertainty message. The application handles arithmetic, exact lookups and treatment decision boundaries.
4. **Inspect the result.** Open a citation to see the highlighted excerpt. When available, expand **How this answer was written** for sentence attribution. A separate caveat or date heading can come from the application.

**Use full records instead** selects a different context strategy. Long collections may still require focused search. It can take longer and may miss details. Neither mode sends records to an external model.

## Tech Stack

| Component | Technology | Purpose |
| --- | --- | --- |
| Interface | React 19, TypeScript, Vite | Build the reader, history editor and visit list |
| Local API | Python 3.12, FastAPI, Uvicorn | Serve the built interface and handle requests |
| Validation | Pydantic | Check API data and the model’s structured selections |
| Documents | pypdf 6.21.4 | Extract text for passage verification |
| Storage | SQLite | Store PDFs, citations, notes and visit questions |
| Local answer generation | [Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF), GGUF Q4_K_M | Select evidence and compose answers on CPU with a 12,288-token Reader context |
| Semantic search | [all-MiniLM-L6-v2](https://huggingface.co/second-state/All-MiniLM-L6-v2-Embedding-GGUF), GGUF Q8_0 | Find related passages with a second loopback process on a dynamically allocated port |
| Inference | [llama.cpp b13755](https://github.com/ggml-org/llama.cpp/releases/tag/b13755) | Run the model on the CPU at `127.0.0.1:8081` |

The Pana kit supplied the design assets, review tools and position map. The repository includes the font licenses for [DM Sans](frontend/assets/fonts/dm-sans/OFL.txt) and [Fraunces](frontend/assets/fonts/fraunces/OFL.txt). See [model sources and license notes](docs/model-comparison.md#weights-and-runtime) for the separately downloaded weights.

## System Requirements

| Resource | Requirement or tested configuration |
| --- | --- |
| Operating system | Tested on Windows 11 Pro x64. The installer also targets Ubuntu x64. Linux and manual macOS setup are unverified. |
| Python | 3.12.x with pip and venv. Tested with 3.12.16. |
| Node.js | 22.12 or newer with npm. Tested with Node 26.13.1 and npm 11.20.0. |
| RAM | Designed for and tested on an 8 GB laptop. No minimum established. |
| Free disk space | Allow several GB for packages, the build, runtime and database. Qwen uses about 1.12 GB of storage and MiniLM about 25 MB. |
| CPU | Tested on an Intel Core i5-7200U with AVX2. Automated setup requires x86-64. |
| GPU | No dedicated GPU required. |
| Internet | Needed to clone the repository and download dependencies, weights and llama.cpp. Normal use works offline after setup and import. |
| Browser | A modern browser. Tested with Chrome on Windows. |

## Installation

[Windows](#windows) · [macOS](#macos) · [Linux](#linux)

The source repository is public. For the supplied records you need a separate copy of `mayas-documents.zip`. The archive is excluded from Git. Keep it zipped alongside the cloned `Pana` directory. If it is elsewhere, replace the quoted path after `--zip`. The importer expects the original PDFs that match `config/anchors.json`.

The default data directory is `.pana` in your home folder. The importer creates `records.sqlite3` and its schema automatically. To use another directory, set `PANA_HOME` to an absolute path outside the repository before setup and in every subsequent shell. Leave `PANA_MODEL` unset for the default `qwen25` profile. Pana does not load `.env` files.

### Windows

**1. Install the prerequisites.** On 64-bit Windows, install [Git](https://git-scm.com/install/windows), the [Python install manager](https://www.python.org/downloads/windows/) and [Node.js](https://nodejs.org/en/download) with npm. Open a new PowerShell window. Skip the first command if Python 3.12 is already installed. If `curl.exe` is missing, install [curl for Windows](https://curl.se/windows/).

```powershell
py install 3.12
py -3.12 --version
git --version
node --version
npm.cmd --version
curl.exe --version
```

Check that Node is at least 22.12. If `py` is unavailable, run `python --version`. Use `python setup.py` in step 2 only if it reports 3.12.x.

**2. Clone and build.** [The setup script](setup.py) creates `.venv`, installs the locked Python packages, downloads and checks the SHA-256 hashes of Qwen, MiniLM and the Windows CPU runtime, and extracts `llama-server.exe`. It then installs the locked npm dependencies with install scripts disabled and builds the frontend.

```powershell
git clone --branch feat/reader-grounded-conversations https://github.com/PRAZPC/Pana.git
cd Pana
py -3.12 setup.py
.\.venv\Scripts\Activate.ps1
```

**3. Import and verify.** Keep the original `mayas-documents.zip` one directory above `Pana`. The importer creates the database. Look for 10 documents, 10 pages, 53 verified passages and zero failures, invalid mappings or duplicates. The last command checks the local assets, database and ports.

```powershell
python scripts/import_records.py --zip "..\mayas-documents.zip" --anchors config/anchors.json
python scripts/verify.py
python scripts/doctor.py
```

**4. Start Pana.**

```powershell
python start.py
```

Wait for `Model ready` and open [http://127.0.0.1:8000](http://127.0.0.1:8000). Press Ctrl+C in PowerShell to stop. To restart from the repository root, run `.\.venv\Scripts\python.exe start.py`.

### macOS

**Unverified on both Apple Silicon and Intel.** Skip `setup.py` on macOS. It rejects ARM64 and selects a Linux binary on Intel Macs. This manual procedure places a native server at the [path Pana launches](backend/model.py). Installing a server on `PATH` alone is insufficient.

**1. Install the prerequisites.** In Terminal, run `xcode-select --install` if the Command Line Tools are missing. Wait for installation to finish. They provide Git and the compiler. Use `uname -m` in a native terminal to identify your Mac.

On Apple Silicon (`arm64`), install [Homebrew](https://brew.sh/) and follow its shell setup instructions. Install [Python 3.12](https://formulae.brew.sh/formula/python@3.12) and [Node 24](https://formulae.brew.sh/formula/node@24) with npm.

```zsh
brew install python@3.12 node@24
export PATH="$(brew --prefix node@24)/bin:$PATH"
```

On Intel (`x86_64`), install [Python 3.12 for macOS (universal2)](https://www.python.org/downloads/release/python-31210/), [Node.js 24 for macOS x64](https://nodejs.org/en/download) and [CMake](https://cmake.org/download/). For CMake.app in Applications, run `export PATH="/Applications/CMake.app/Contents/bin:$PATH"`.

**2. Clone and build.** Check that Python reports 3.12.x and Node is at least 22.12. Create the virtual environment, install both sets of locked dependencies and build the interface.

```zsh
python3.12 --version
node --version
npm --version
git clone --branch feat/reader-grounded-conversations https://github.com/PRAZPC/Pana.git
cd Pana
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
npm --prefix frontend ci --ignore-scripts --no-audit --no-fund
npm --prefix frontend run build
```

**3. Download Qwen and MiniLM.** Keep this shell open. These commands use the URL, filename and SHA-256 digest from the [model configuration](backend/model_config.py). Continue only after the checksum passes.

```zsh
export PANA_HOME="${PANA_HOME:-$HOME/.pana}"
mkdir -p "$PANA_HOME/b13755"
model="$(python -c 'from backend.model import WEIGHT; print(WEIGHT)')"
url="$(python -c 'from backend.model import CONFIG; print(CONFIG.url)')"
digest="$(python -c 'from backend.model import HASH; print(HASH)')"
curl -fL --retry 3 "$url" -o "$model.part" &&
  echo "$digest  $model.part" | shasum -a 256 -c - &&
  mv "$model.part" "$model"
embedding="$(python -c 'from backend.semantic import WEIGHTS; print(WEIGHTS)')"
expected="$(python -c 'from backend.semantic import DIGEST; print(DIGEST)')"
curl -fL --retry 3 "https://huggingface.co/second-state/All-MiniLM-L6-v2-Embedding-GGUF/resolve/544f204f2eaa2d71361ffc74d6df7170285b286a/$(basename "$embedding")" -o "$embedding.part" &&
  echo "$expected  $embedding.part" | shasum -a 256 -c - &&
  mv "$embedding.part" "$embedding"
```

**4. Install one native runtime.** The [b13755 release assets](https://github.com/ggml-org/llama.cpp/releases/expanded_assets/b13755) include a macOS ARM64 archive. Intel Macs need a source build for this release.

On Apple Silicon, verify the archive and extract the server with its libraries.

```zsh
archive="$PANA_HOME/llama-macos-arm64.tar.gz"
curl -fL --retry 3 https://github.com/ggml-org/llama.cpp/releases/download/b13755/llama-b13755-bin-macos-arm64.tar.gz -o "$archive" &&
  echo "8517b928fb085408e0f6d78e551965fad6202185ad4a99d53f3f79b7357ce8a5  $archive" | shasum -a 256 -c - &&
  tar -xzf "$archive" -C "$PANA_HOME/b13755" --strip-components 1
```

On Intel, build the CPU server from the pinned tag and install the executable.

```zsh
src="$PANA_HOME/llama-src-b13755"
git clone --depth 1 --branch b13755 https://github.com/ggml-org/llama.cpp.git "$src"
cmake -S "$src" -B "$src/build" -DCMAKE_BUILD_TYPE=Release \
  -DBUILD_SHARED_LIBS=OFF -DGGML_METAL=OFF -DLLAMA_BUILD_SERVER=ON \
  -DLLAMA_BUILD_UI=OFF -DLLAMA_OPENSSL=OFF
cmake --build "$src/build" --config Release --target llama-server -j 2
install -m 755 "$src/build/bin/llama-server" "$PANA_HOME/b13755/llama-server"
```

**5. Verify inference and import the records.** On either Mac, check that the server can run a sample request. Place the original `mayas-documents.zip` one directory above `Pana`. Import creates the database. Expect 10 documents, 10 pages, 53 verified passages and no errors.

```zsh
chmod u+x "$PANA_HOME/b13755/llama-server"
python -m backend.model
python scripts/import_records.py --zip "../mayas-documents.zip" --anchors config/anchors.json
python scripts/verify.py
python scripts/doctor.py
```

**6. Start Pana.**

```zsh
python start.py
```

Wait for `Model ready` and open [http://127.0.0.1:8000](http://127.0.0.1:8000). Press Ctrl+C in Terminal to stop. Restart from the repository root with `.venv/bin/python start.py`.

### Linux

**Unverified on Linux.** These Bash commands target Ubuntu 24.04 x86-64 with Node.js 22.12 or newer. On Debian, use equivalent packages for Python 3.12 with venv, OpenSSL 3, OpenMP and the C++ runtime. Package names and Python availability vary by release. The installer downloads an Ubuntu x64 binary and does not support Linux ARM64.

**1. Install the prerequisites.** Enable Ubuntu’s Universe repository if [python3.12-venv](https://packages.ubuntu.com/python3.12-venv) is unavailable. The prebuilt runtime needs no compiler.

```bash
sudo apt update
sudo apt install -y git curl ca-certificates python3.12 python3.12-venv libgomp1 libstdc++6 libssl3t64
python3.12 --version
uname -m
```

In WSL, install Linux tools inside the distribution and clone under your Linux home directory. If apt cannot find Python 3.12, check `cat /etc/os-release` and use a distribution that supplies Python 3.12 and its matching venv package, or install a standalone Python 3.12 with pip support. Check `command -v python3.12` and `python3.12 -m ensurepip --version`. Avoid using an interpreter inside a different project’s environment. If setup stops at `ensurepip`, preserve the incomplete `.venv` by renaming it and rerun setup with the working interpreter. Wait for setup to finish before activation or server checks.

If you need Node.js, install Node 24 with [nvm](https://github.com/nvm-sh/nvm). Skip the clone if nvm is already installed in `~/.nvm`. Load `nvm.sh` again in any new shell where you need npm.

```bash
git clone --depth 1 --branch v0.42.0 https://github.com/nvm-sh/nvm.git "$HOME/.nvm"
source "$HOME/.nvm/nvm.sh"
nvm install 24
node --version
npm --version
```

**2. Clone and build.** The installer creates `.venv`, installs the locked Python packages, verifies the Qwen, MiniLM and Ubuntu runtime downloads against SHA-256 hashes, and unpacks the server and its libraries. It runs `npm ci` with install scripts disabled and builds the frontend.

```bash
git clone --branch feat/reader-grounded-conversations https://github.com/PRAZPC/Pana.git
cd Pana
python3.12 setup.py &&
source .venv/bin/activate &&
server="${PANA_HOME:-$HOME/.pana}/b13755/llama-server" &&
{ test -x "$server" || chmod u+x "$server"; } &&
python -m backend.model
```

Check for `qwen25 ready` and a successful sample request. If the server fails, run `ldd "$server"` to check for missing libraries.

**3. Import and verify.** Place the original `mayas-documents.zip` one directory above `Pana`. The importer initializes SQLite. Check the verification output for 10 documents, 10 pages, 53 verified passages and no errors.

```bash
python scripts/import_records.py --zip "../mayas-documents.zip" --anchors config/anchors.json
python scripts/verify.py
python scripts/doctor.py
```

**4. Start Pana.**

```bash
python start.py
```

Wait for `Model ready` and open [http://127.0.0.1:8000](http://127.0.0.1:8000). Press Ctrl+C in the terminal to stop. Restart from the repository root with `.venv/bin/python start.py`.

## Running Offline

1. Complete installation, including the frontend build, model download, runtime and document import.
2. With Pana stopped and the virtual environment active, run `python scripts/verify.py` and `python scripts/doctor.py`. Confirm that the import passes and the diagnostic prints `Offline preflight complete`.
3. Disconnect from the internet.
4. From the repository root, run `.\.venv\Scripts\python.exe start.py` on Windows or `.venv/bin/python start.py` on macOS or Linux.
5. When the model is ready, open [http://127.0.0.1:8000](http://127.0.0.1:8000).
6. Ask a question and select **View source** to inspect the supporting passage.

Model loading and response times depend on CPU speed and available memory. Startup uses local files and does not download missing assets.

## Usage

- **Ask** — Try “What changed in my medicines?” or “What should I remember for my next visit?” Select **Ask my records**.
- **Check a citation** — Choose **Read the full wording** to expand an excerpt. Use **View source** to inspect the page, then **Download original PDF** to open the original in your PDF reader.
- **My history** — Write a personal note and choose **Save to My history**. To revise it, select **Edit**, then **Save changes**. Ask “What did I write down?” to find your notes.
- **Visit list** — Edit a suggested question and choose **Save for my visit**. Open the list, select the questions to bring and choose **Print my questions**.

## Project Structure

```text
Pana/
├── backend/             API, document import, evidence selection and SQLite schema
├── config/anchors.json  Reviewed passage locations for the supplied PDFs
├── docs/                Technical documentation and sample screens
├── frontend/            React interface, local assets and frontend tests
├── scripts/             Import, diagnostics and integration checks
├── tests/               Python tests
├── requirements.lock    Pinned Python packages
├── setup.py             Online setup for Windows and Ubuntu x64
└── start.py             Local application and model launcher
```

<a name="verification"></a>

## Running Tests

Run from the repository root with `.venv` active and Pana stopped. In PowerShell, use `npm.cmd` if script execution is restricted.

| Check | Command |
| --- | --- |
| Backend tests | `python -m pytest -q` |
| Frontend tests | `npm --prefix frontend test` |
| TypeScript check followed by a Vite production build | `npm --prefix frontend run build` |
| Imported PDFs and passage locations | `python scripts/verify.py` |
| Local files, database and ports | `python scripts/doctor.py` |
| Browser journey with fictional records, including citations, keyboard focus and saved notes | `python scripts/browser.py` |
| Same browser journey with Qwen and cancellation checks | `python scripts/browser.py --real` |
| Real model startup and evidence selection | `python -m backend.model` |

Browser checks use Chrome on Windows or Playwright Chromium on Linux and macOS. Install the browser before going offline. The fixture creates a disposable database. The default check uses a model double. Use the real-model check separately with Pana stopped.

## Troubleshooting

| Problem | Solution |
| --- | --- |
| Python command missing | Reopen the shell after installation. Try `py -3.12 --version` on Windows or `python3.12 --version` on macOS and Linux. |
| Unsupported Python version | Use Python 3.12.x. If a different interpreter created `.venv`, move it aside and repeat setup with 3.12. |
| Node.js version mismatch | Check `node --version` and switch to Node 22.12 or newer with npm. |
| Activation fails | Replace `python` in each command with `.\.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on macOS and Linux. |
| Model missing or checksum mismatch | Check `PANA_HOME`. Move a damaged GGUF aside and repeat online setup or the macOS weight download. |
| Server missing or fails to launch | Check `b13755` under the data directory for `llama-server.exe` on Windows or executable `llama-server` elsewhere. Restore the matching runtime and libraries using your platform’s instructions. |
| ZIP or documents missing | Check the filename and `--zip` path. Use the unmodified archive with `--anchors config/anchors.json` and rerun import. Without the archive, `python start.py --demo` opens a separate stationery example after setup. |
| Port already in use | Stop the other Pana instance or free ports 8000 and 8081 before running diagnostics or starting Pana. |
| Insufficient memory | Close memory-heavy applications. Use `python start.py --no-model` to browse documents and edit lists without inference. |
| Slow first launch | Allow time for the weight checksum and model load. If startup times out, stop Pana and run `python -m backend.model` separately. |
| Frontend build fails | Check Node and npm. Run `npm --prefix frontend ci --ignore-scripts --include=optional`, then `npm --prefix frontend run build`. The build needs the platform-specific optional binaries. |

## Limitations

- Only the supplied synthetic PDFs have reviewed passage locations. Check the original PDF for layout, table context or extraction errors.
- The model can misinterpret ambiguous questions or miss relevant evidence. A verified quotation may still be incomplete.
- Qwen processes one generation at a time. The first semantic search may need to embed the local collection. Compound requests can take several model calls.
- Conversation context is limited. Check the subject and date after switching topics. Some answers repeat chart wording or omit a relevant detail.
- An explicit topic change starts a fresh search within the thread. When returning to an earlier subject, name the subject and visit if possible. Reader may ask for clarification when several encounters share a heading.
- Pana has no login and does not encrypt its database. Anyone with file access can read records, saved questions and earlier note revisions. Use synthetic data only.
- Pana has not been clinically validated and cannot replace professional medical advice.

## AI-Assisted Development

AI-assisted coding tools were used during the development of this project.
