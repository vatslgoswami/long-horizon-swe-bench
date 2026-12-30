# Abundant Take-Home: Environment Setup
This README tells you how to set up your development environment for the take-home assignment. We supply a dev container for editors that support Dev Containers, for example VS Code. The dev container is the fastest way to start. If you do not use it, a local setup is also easy.

## Background
For this assignment, you get a personal API key. The key works only with the Abundant API gateway. With it, you can run Harbor tasks on Anthropic models at no cost to you. The `task.toml` file of the sample task contains some of this configuration. Make sure that each new task that you make contains it too. The section "Rules for each task" in `Abundant Take Home.pdf` tells you what each field does.

The key serves one model, `claude-sonnet-5-6`, which is the model under test. If you ask for a different model, the gateway returns `403`.

## Set up your development environment

### Prerequisites

- **Docker Desktop**, or a compatible tool. Start it before you continue. We recommend **8 GB+ memory** in Settings → Resources.

### Dev Container (recommended)

To use Dev Containers, you need **VS Code** (or a compatible editor) with the **Dev Containers** extension (`ms-vscode-remote.remote-containers`). **Note for Apple Silicon:** use multi-arch base images in your task Dockerfiles (`ubuntu`, `debian`, `python`, …). Images that support only amd64 do not run inside the container.

1. Unzip this folder and open it in VS Code.
2. When VS Code asks, click **"Reopen in Container"**. You can also use Cmd/Ctrl-Shift-P → *Dev Containers: Reopen in Container*. The first build takes a few minutes.
3. Your personal API key is already in the `.env` file, so you do not need to set it. If `.env` is not there, make it again from `.env.example`. Use the API key that `Abundant Take Home.pdf` shows.
4. Open a terminal and check the full setup:
   ```bash
   bash scripts/doctor.sh
   ```
5. Run the sample task. The first run builds the task image, so it can take a few minutes:
   ```bash
   harbor run -p restaurant-weekly-cost-control-audit -a claude-code -m claude-sonnet-5-6
   ```
6. Examine the results of the sample run, and make sure that it completed correctly. To see the results in your browser in a format that is easier to read, use `harbor view jobs`.

### Local setup

Docker-in-Docker sometimes does not work correctly. If you prefer a local setup, do the steps below.

1. Make sure that Docker runs.

2. Install [uv](https://docs.astral.sh/uv/), and then install Harbor:
   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   uv tool install harbor==0.26.0
   ```
3. Export your credentials. The API key is in the `.env` file of this folder, and `Abundant Take Home.pdf` also shows it:
   ```bash
   export ANTHROPIC_API_KEY=<your thg_ token>
   ```
   Harbor sends `ANTHROPIC_API_KEY` into each trial.
4. Check your credentials with our gateway. The expected result is `200`:
   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' https://take-home-automation.vercel.app/v1/messages \
     -H "x-api-key: $ANTHROPIC_API_KEY" -H "anthropic-version: 2023-06-01" \
     -H "content-type: application/json" \
     -d '{"model":"claude-sonnet-5-6","max_tokens":1,"messages":[{"role":"user","content":"ping"}]}'
   ```
5. Work from this folder. The `task.toml` file of each task sends the model calls to our gateway. So `harbor run …` works the same as in the dev container.

## Make your own tasks

Use the same layout as the sample task (`restaurant-weekly-cost-control-audit/`):

```
your-task/
├── instruction.md          # what the agent is asked to do
├── task.toml               # metadata, timeouts, resources, network access,
│                           #   and the users of the agent and the verifier.
│                           #   Keep each field of the sample. Set [task].name
│                           #   to "abundant/<the folder name of your task>".
├── environment/Dockerfile  # the world the agent works in (+ any data files)
├── tests/                  # verifier: test.sh + tests that compute the reward.
│                           #   Harbor copies it in after the agent stops.
└── solution/               # golden solution (solve.sh)
```

Each task runs with closed internet access. The sample declares `network_mode = "allowlist"` with our gateway as the only host, so a trial can reach the model API and nothing else. Keep these two lines in each task. Thus, put each tool that the task needs in `environment/Dockerfile`, as the sample does:

- Install the CLI of the `claude-code` agent in the image, at a pinned version with a SHA-256 check. Harbor then does not install it when the trial starts.
- Copy each file and package that the agent needs into the image.
- Do not install a tool in `tests/test.sh`. The verifier of the sample uses only Python and a library that the task itself needs.
- Do not put a tool that only the verifier uses in the image. Put it in `tests/`.

The sample files have no comments, and your task files must have none that name Harbor, Oddish, or the verifier. The section "Rules for each task" in `Abundant Take Home.pdf` gives the full rules.

Do not fetch the upstream repository of a task, with its history, into the image. The history can contain the fix.

Use plain `harbor` commands to run a task:

```bash
harbor run -p path/to/your-task -a oracle                                  # golden solution → expect reward 1
harbor run -p path/to/your-task -a nop                                     # no-op agent → expect reward 0
harbor run -p path/to/your-task -a claude-code -m claude-sonnet-5-6 -k 3   # model under test, 3 trials
```

The brief asks for at least 3 trials of the model under test on each retained task, which is each task in `samples/`. The `-k 3` flag gives 3 trials. A task with fewer than 3 trials in `jobs/` does not go into the set that the headroom definition uses. The pass@1 of a task is the number of trials with a reward of 1, divided by the number of trials. The pack shows headroom when the mean pass@1 of the set is 40% or less. For each retained task, submit the output of all three commands. The oracle and nop runs in `jobs/` show us that each verifier accepts a correct answer and rejects an agent that does nothing. All other `harbor run` flags work as the Harbor docs describe.

## Problems and fixes

| Problem | Fix |
|---|---|
| `doctor.sh` reports 401 | Make sure that the API key in `.env` has no typo and no extra spaces. To make `.env` again, use `.env.example` and the API key in your PDF. If you edit files on Windows, save them again with LF line endings. If the problem continues, ask us for a new API key. |
| The container build fails, or the container runs out of memory | Set the Docker Desktop memory to 8 GB+, and then use *Rebuild Container*. |
| `harbor: command not found` | Run `bash .devcontainer/post-create.sh`, and then open a new terminal. |
| The disk is full during runs | Inside the container, run `docker system prune -af`. |
| You changed the `.devcontainer/` configuration | Use Cmd/Ctrl-Shift-P → *Dev Containers: Rebuild Container*. |
| Model runs fail with 401 or other auth errors | Use a terminal inside the container, because that terminal exports your API key. Make sure that the `task.toml` file of your task keeps the `[environment.env]` gateway block of the sample. Then check with `bash scripts/doctor.sh`. |
| A 403 error says that the key may only call `claude-sonnet-5-6` | A command asked the gateway for a different model. The usual cause is a bare `harbor check`, which uses a different model by default. Give it `-m claude-sonnet-5-6`. |
