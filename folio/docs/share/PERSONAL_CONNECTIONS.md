# Connect Your Own Accounts

There is no shared Folio account. Use your own computer login, AI account,
private tunnel, and repositories. Nothing from the original author's accounts
is included. You can use the editor without connecting any external account.

## Codex

Install the official Codex CLI, then run `codex login` and complete the browser
sign-in with **your ChatGPT account**. Check `codex login status`. Subscription
sign-in and API-key billing are distinct; Folio requires ChatGPT sign-in and
removes model API keys from its child environment.
[Official authentication guide](https://learn.chatgpt.com/docs/auth).

Restart Folio after installation. Set `FOLIO_CODEX` if the executable is not on
PATH (macOS can also detect the Codex app's executable). For example:

```sh
FOLIO_CODEX="$(command -v codex)" .venv/bin/python launch_latex_studio.py
```

Select a paper and ask Codex to read its title without editing anything. The
chat uses that paper's current text and selection, with a separate conversation
per paper. High is the default effort; available higher efforts depend on your
chosen model. No model or account is forced by this package beyond ChatGPT login.

Folio's local math-paper-writing skill is included. A paper can reference its
own research through `manuscript/research/INDEX.md`. Do not link another person's
data or credentials. Requests to inspect linked research authorize read-only
access; they do not submit experiments or edit those research files.

## ChatGPT

Follow [ChatGPT Connector](CHATGPT_CONNECTOR.md). Each friend must create their
own tunnel associated with their own ChatGPT workspace. The tunnel authenticates
the connection; being signed in to Safari or Chrome alone does not connect Folio.

In the ChatGPT conversation, first ask it to list Folio papers, then explicitly
name the paper and project ID. Select that same paper in Folio. Ask it to read
the manuscript title without editing. Confirm the title and the latest tool call
in Folio's ChatGPT panel before asking for edits. This tests routing, not account
identity; check your account in ChatGPT itself.

Folio applies ChatGPT-requested edits automatically and commits them locally.
The Version history button restores previous source by creating a new commit.
ChatGPT may still show its own tool approval prompts; Folio cannot bypass those.
Access is per paper: only enable papers you want available to this tunnel.

## Your Git or GitHub Repository

Folio initializes **local Git history per manuscript**, with automated commits
attributed to `Folio <folio@localhost>`. It does not create remote repositories or
push changes. To back up a paper, create an empty **private** repository in your
own GitHub/GitLab account and authenticate using your usual SSH key or credential
manager. Do not put a password or access token inside the remote URL.

After the first launch, for the starter paper, run these from the `folio` folder:

```sh
git -C workspace/manuscript status
git -C workspace/manuscript remote -v
git -C workspace/manuscript remote add origin git@github.com:YOUR_ACCOUNT/YOUR_PRIVATE_REPO.git
git -C workspace/manuscript log --oneline -5
git -C workspace/manuscript ls-files
```

Inspect the tracked files and commit history before uploading. When satisfied:

```sh
git -C workspace/manuscript push -u origin main
```

Replace the example URL and, for another paper, use its `papers/<id>/manuscript`
directory. If `origin` already exists, inspect it; do not blindly replace it.
Use a different remote repository for each paper. Branches and Git conflicts are
managed with your Git client, not by auto-sync. Stop editing before pulling or
switching branches; reopen the editor afterward.

To version the **app code** separately, initialize Git in the `folio` folder.
The distribution's `.gitignore` excludes papers, runtime state, credentials,
dependency folders, and logs. Still inspect `git diff --cached` before committing.
Never use a manuscript repository to store API keys. A remote push is an explicit
upload, not part of installing or running Folio.
