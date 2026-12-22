# ds4-predict-ui

A lightweight local web UI and a minimal patch for `ds4-server` ([antirez/ds4](https://github.com/antirez/ds4)) to inspect the next-token probability distribution and compare two **`min-p`** sampling thresholds live (e.g., `0.05` vs `0.005`).

![ds4-predict-ui screenshot](example_image.png)

> **Note & Credits:** This project is an independent replica inspired by [**Salvatore Sanfilippo's (antirez) video**](https://youtu.be/vWOQFvroB1I) on the `min-p` sampling dilemma. The official tool shown in the video (*DwarfStar Predict*) is currently an internal tool that has not been released yet. This implementation contains no private code: it exclusively uses functions already available in the public `ds4` codebase (`ds4_session_top_logprobs` and `ds4_token_text`).

## Features

- **Side-by-Side A/B Sampling Comparison:** Compare two sampling configurations (**A** and **B**) in real time against a `ds4_server` backend, with independent `min-p`, `top-p`, and `top-k` parameters, shared `temperature`, and optional fixed `seed` for reproducible runs (`base_seed + i` across multiple continuations).
- **Live Next-Token Distribution & Filtering:** Inspect the top next-token candidates with raw probability, relative probability (vs. top-1), and renormalized probabilities after both **A** and **B** cutoffs. Search tokens by text or filter by status (*All*, *Kept by A*, *Kept by B*, *Only B*).
- **Interactive Token Stepping:** Click any token in the table to append it to the assistant reply and immediately fetch the next step, use **Sample one** to draw from distribution **A**, or step back with **Undo token**.
- **Entropy & Distribution Chart:** Live Shannon entropy (in bits) with a confidence hint, paired with a compact SVG bar chart (square-root scaled for readability) showing the top 40 tokens and dashed cutoff markers for **A** and **B**.
- **Full-Continuation Token Highlighting:** Powered by step-by-step `content` logprobs from the patched `ds4_server`, tokens in **B** continuations that would have been cut by **A**'s `min-p` threshold are highlighted in green with tooltips showing absolute and relative probabilities.
- **Continuation Controls & Metrics:** Stream multiple continuations progressively with real-time **Stop A / Stop B** cancellation (`AbortController`), hide/show toggle, per-card metrics (`% cut by A`, average logprob, token count, and finish reason), and a **Use as reply** button to promote any continuation into the active prompt.
- **Branching (Session Snapshots):** Save and restore snapshots of prompts, replies, sampling parameters, token distributions, and continuations directly in `localStorage`.
- **Export & Modes:** Switch between **Chat · direct reply** (inserts `<s>[INST]...[/INST][THINK][/THINK]`) and **Raw prompt** modes, toggle between **Light** and **Dark** themes (persisted in `localStorage`), and export experiments as **JSON** or **Markdown**.

## Cross-Platform Compatibility
Both `dwarfstar_predict.html` (pure HTML/CSS/JS, zero dependencies) and `patch_ds4_server.py` are OS- and GPU-backend-agnostic. The patch only modifies `ds4_server.c`, so it works across all backends supported by `ds4`: **Metal** (macOS), **CUDA** (NVIDIA), **ROCm** (AMD / Strix Halo), and **CPU**.

## Usage

### 1. Patch `ds4_server.c`
Copy `patch_ds4_server.py` into your `ds4` repository folder and run it:

```bash
python3 patch_ds4_server.py
```

The script automatically creates a backup at `ds4_server.c.bak` and applies two minimal changes:
1. Exposes `logprobs.top_logprobs` in the `/v1/completions` JSON response (using `ds4_session_top_logprobs` and `ds4_token_text`).
2. Makes `/v1/completions` truly *raw*, disabling the automatic `[INST]...[/INST]` chat template wrapping.

### 2. Rebuild `ds4-server`
```bash
make ds4-server
```

### 3. Start `ds4-server`
Make sure to pass `--port 8080` and `--cors` (so the browser can reach the local server):

* **macOS (Metal):**
  ```bash
  ./ds4-server --model gguf/<your-model>.gguf --port 8080 --cors
  ```
* **Linux (CUDA / NVIDIA):**
  ```bash
  ./ds4-server --model gguf/<your-model>.gguf --cuda --port 8080 --cors
  ```
  *(If the model does not fit entirely in VRAM, add `--ssd-streaming --ctx 4096 --prefill-chunk 256`.)*
* **Linux (ROCm / AMD / Strix Halo):**
  ```bash
  ./ds4-server --model gguf/<your-model>.gguf --port 8080 --cors
  ```

### 4. Open the UI in your browser
Double-click `dwarfstar_predict.html` to open it in your browser, make sure **ds4_server endpoint** (bottom left) points to `http://127.0.0.1:8080`, and click **▶ Run**.

*(If your browser blocks requests from `file://`, run `python3 -m http.server 8000` inside the same folder and open `http://127.0.0.1:8000/dwarfstar_predict.html`.)*

## Restore Original `ds4_server.c`
```bash
mv ds4_server.c.bak ds4_server.c && make ds4-server
```

## Notes
- The server patch works with any model supported by `ds4`. In the UI, **`Chat · direct reply`** uses Mistral's chat template (`<s>[INST]...[/INST][THINK][/THINK]...`), so for other model families     use **`Raw prompt`** mode (or adjust `buildPrompt()` in `dwarfstar_predict.html`).
- Patch tested against `antirez/ds4` as of **December 2026**. If future updates refactor `ds4_server.c`, the string anchors in the patch script may need updating.
- License: MIT.
