# Deploying on SimonBB

> Fill in the bracketed items from the course deployment instructions (or from how the
> Travel Agent assignment was launched). Do not guess the port or URL.

- **Public URL:** https://simonbb.com/app/clinicops/
- **Host / port:** crait10 / **10285** (assigned by SimonBB when the app was created)
- **How the URL was registered:** simonbb.com → My Stuff → Apps → Create a New App
  (Path `clinicops`, type Web). SimonBB assigns the port.
- **Extra Streamlit flags:** none needed (same setup as the Travel Agent app)

## 1. Get the code onto SimonBB

Upload the release zip to your JupyterLab home folder, then in a JupyterLab terminal:

```bash
cd ~
rm -rf clinicops-decision-agent            # removes the previous copy
python -m zipfile -e <release>.zip clinicops-decision-agent
cd clinicops-decision-agent
```

## 2. Install anything missing and run the preflight check

```bash
python -m pip install --user -r requirements.txt   # only needed if check_env reports FAIL
python scripts/check_env.py
python -m pytest
```

`check_env.py` should show 0 FAIL. It also prints the real model name behind `simonbb`
and runs one tool-calling request. Copy the "Model" line for the presentation Q&A.

## 3. Start the app in the background

```bash
bash scripts/run_app.sh start <PORT>
bash scripts/run_app.sh status
```

The app keeps running after you close the terminal. If the platform needs extra flags:

```bash
STREAMLIT_EXTRA_ARGS="<flags from course instructions>" bash scripts/run_app.sh start <PORT>
```

Stop it with `bash scripts/run_app.sh stop`. Logs: `logs/streamlit.log`.

## 4. Verify like the professor will

1. Open the public URL in a private/incognito window.
2. The sidebar should say **LLM available (simonbb)** and show the model name.
3. Click **Recommend actions** on Site 1 / Primary Care; the evidence check should pass.
4. Ask "Why did pediatric visits drop at Site 2 last week?" and confirm the evidence path
   says `llm_agent`.

## 5. Things to confirm with the course staff

- Does the JupyterLab server shut down after inactivity? If yes, the app stops too and must
  be restarted before the professor reviews it.
- Is there a usage limit on the `simonbb` model?
- Must the app stay online after the presentation for grading?

## Updating to a new version (keeps evaluation results)

```bash
cd ~/clinicops-decision-agent && bash scripts/run_app.sh stop
cp -r ~/clinicops-decision-agent/eval/results ~/eval_results_backup
cd ~ && rm -rf clinicops-decision-agent
python -m zipfile -e <release>.zip clinicops-decision-agent
cp ~/eval_results_backup/* ~/clinicops-decision-agent/eval/results/
cd ~/clinicops-decision-agent && python -m pytest -q
bash scripts/run_app.sh start 10285
```
