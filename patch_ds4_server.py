import shutil
import sys

path = "ds4_server.c"
shutil.copy2(path, path + ".bak")

with open(path, "r", encoding="utf-8", newline="") as f:
    src = f.read()

# 1. Buffer e helper per catturare top_logprobs (primo token) e content logprobs (step-by-step)
anchor_decl = "static bool final_response("
decl = """static buf g_last_top_logprobs = {0};
static buf g_step_logprobs = {0};
static int g_step_logprobs_count = 0;

static void capture_top_logprobs(ds4_engine *engine, ds4_session *session, int k) {
    g_last_top_logprobs.len = 0;
    if (k <= 0) return;
    if (k > 100) k = 100;
    ds4_token_score scores[100];
    int n = ds4_session_top_logprobs(session, scores, k);
    if (n <= 0) return;
    buf_puts(&g_last_top_logprobs, ",\\"top_logprobs\\":[{");
    for (int i = 0; i < n; i++) {
        size_t plen = 0;
        char *piece = ds4_token_text(engine, scores[i].id, &plen);
        char *tmp = malloc(plen + 1);
        if (tmp) {
            memcpy(tmp, piece, plen);
            tmp[plen] = '\\0';
            if (i > 0) buf_putc(&g_last_top_logprobs, ',');
            json_escape(&g_last_top_logprobs, tmp);
            buf_printf(&g_last_top_logprobs, ":%.6f", (double)scores[i].logprob);
            free(tmp);
        }
    }
    buf_puts(&g_last_top_logprobs, "}]");
}

static void record_step_logprob(ds4_engine *engine, ds4_session *session, int chosen_token) {
    ds4_token_score scores[100];
    int n = ds4_session_top_logprobs(session, scores, 100);
    if (n <= 0) return;
    double top_lp = (double)scores[0].logprob;
    double chosen_lp = (double)scores[n - 1].logprob;
    for (int i = 0; i < n; i++) {
        if (scores[i].id == chosen_token) {
            chosen_lp = (double)scores[i].logprob;
            break;
        }
    }
    size_t plen = 0;
    char *piece = ds4_token_text(engine, chosen_token, &plen);
    char *tmp = malloc(plen + 1);
    if (!tmp) return;
    memcpy(tmp, piece, plen);
    tmp[plen] = '\\0';
    if (g_step_logprobs_count > 0) buf_putc(&g_step_logprobs, ',');
    buf_puts(&g_step_logprobs, "{\\"token\\":");
    json_escape(&g_step_logprobs, tmp);
    buf_printf(&g_step_logprobs, ",\\"logprob\\":%.6f,\\"top_logprob\\":%.6f}", chosen_lp, top_lp);
    g_step_logprobs_count++;
    free(tmp);
}

"""
if anchor_decl not in src:
    sys.exit("Errore: anchor_decl non trovato in ds4_server.c")
src = src.replace(anchor_decl, decl + anchor_decl, 1)

# 2. Cattura top_logprobs sul primo token e step logprob su ogni token generato per /v1/completions
anchor_sample = """        int token = j->req.ignore_eos ?
            ds4_session_argmax_ignoring_eos(slot->session,
                                            j->req.think_mode) :
            ds4_session_sample(slot->session, temperature, top_k,
                               top_p, min_p, &rng);"""
patch_sample = """        if (completion == 0 && j->req.kind != REQ_CHAT) {
            g_step_logprobs.len = 0;
            g_step_logprobs_count = 0;
            capture_top_logprobs(s->engine, slot->session, 40);
        }
        int token = j->req.ignore_eos ?
            ds4_session_argmax_ignoring_eos(slot->session,
                                            j->req.think_mode) :
            ds4_session_sample(slot->session, temperature, top_k,
                               top_p, min_p, &rng);
        if (j->req.kind != REQ_CHAT) {
            record_step_logprob(s->engine, slot->session, token);
        }"""
if anchor_sample not in src:
    sys.exit("Errore: anchor_sample non trovato in ds4_server.c")
src = src.replace(anchor_sample, patch_sample, 1)

# 3. Inietta top_logprobs e content logprobs nella risposta JSON di /v1/completions
anchor_resp = """        buf_puts(&b, ",\\"index\\":0,\\"finish_reason\\":");
        json_escape(&b, finish);
        buf_puts(&b, "}],\\"usage\\":");"""
patch_resp = """        buf_puts(&b, ",\\"index\\":0,\\"finish_reason\\":");
        json_escape(&b, finish);
        if (g_last_top_logprobs.len > 0 || g_step_logprobs_count > 0) {
            buf_puts(&b, ",\\"logprobs\\":{");
            int need_comma = 0;
            if (g_last_top_logprobs.len > 0) {
                /* rimuove la virgola iniziale da g_last_top_logprobs */
                buf_append(&b, g_last_top_logprobs.ptr + 1, g_last_top_logprobs.len - 1);
                g_last_top_logprobs.len = 0;
                need_comma = 1;
            }
            if (g_step_logprobs_count > 0) {
                if (need_comma) buf_putc(&b, ',');
                buf_puts(&b, "\\"content\\":[");
                buf_append(&b, g_step_logprobs.ptr, g_step_logprobs.len);
                buf_putc(&b, ']');
                g_step_logprobs.len = 0;
                g_step_logprobs_count = 0;
            }
            buf_putc(&b, '}');
        }
        buf_puts(&b, "}],\\"usage\\":");"""
if anchor_resp not in src:
    sys.exit("Errore: anchor_resp non trovato in ds4_server.c")
src = src.replace(anchor_resp, patch_resp, 1)

# 4. Rende /v1/completions veramente raw (senza wrapping chat [INST]...[/INST])
old_wrap = """    chat_msgs msgs = {0};
    chat_msg sys = {0};
    sys.role = xstrdup("system");
    sys.content = xstrdup("You are a helpful assistant");
    chat_msgs_push(&msgs, sys);
    chat_msg user_msg = {0};
    user_msg.role = xstrdup("user");
    user_msg.content = prompt;
    prompt = NULL;
    chat_msgs_push(&msgs, user_msg);
    render_request_chat(e, r, &msgs, NULL);
    if (!ds4_engine_is_qwen4_35b(e)) ds4_tokenize_rendered_chat(e, r->prompt_text, &r->prompt);
    chat_msgs_free(&msgs);"""
new_wrap = """    r->prompt_text = prompt;
    prompt = NULL;
    ds4_tokenize_rendered_chat(e, r->prompt_text, &r->prompt);"""
if old_wrap not in src:
    sys.exit("Errore: blocco di wrapping chat non trovato in ds4_server.c")
src = src.replace(old_wrap, new_wrap, 1)

with open(path, "w", encoding="utf-8", newline="") as f:
    f.write(src)

print("Patch applicata con successo! Backup salvato in ds4_server.c.bak")
