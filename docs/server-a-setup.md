<!--
This program has been developed by students from the bachelor Computer Science at Utrecht
University within the Software Project course.
© Copyright Utrecht University (Department of Information and Computing Sciences)
-->

# Server A Setup (CI Runner)

Server A is the production server and GitHub Actions self-hosted runner. The runner executes `make ci-deploy` after every merge to master.

## 1. Create runner user

```bash
useradd -m -s /bin/bash github-runner
loginctl enable-linger github-runner
```

## 2. Get a registration token

On your laptop:

```bash
gh api repos/Triple-One-Intelligence/research-ai/actions/runners/registration-token \
  -X POST --jq '.token'
```

Token is valid for 1 hour.

## 3. Install the runner

On Server A as `github-runner`:

```bash
sudo su - github-runner
mkdir actions-runner && cd actions-runner
curl -o actions-runner-linux-x64-2.323.0.tar.gz -L \
  https://github.com/actions/runner/releases/download/v2.323.0/actions-runner-linux-x64-2.323.0.tar.gz
tar xzf actions-runner-linux-x64-2.323.0.tar.gz

./config.sh \
  --url https://github.com/Triple-One-Intelligence/research-ai \
  --token <TOKEN> \
  --labels linux,production \
  --name research-ai-runner \
  --unattended
```

## 4. Register as a systemd service

```bash
cd /home/github-runner/actions-runner
sudo ./svc.sh install github-runner
sudo ./svc.sh start
```

## 5. Verify

```bash
gh api repos/Triple-One-Intelligence/research-ai/actions/runners \
  --jq '.runners[] | "\(.name): \(.status)"'
```

## Switching servers

The CI workflow targets runners with labels `linux` and `production`. To switch servers, install a runner on the new server with the same labels and de-register the old one:

```bash
./config.sh remove --token <TOKEN>
```
