# Runbook: put Vakta online

For the owner. You need about half a day the first time, plus waiting for the domain and the AWS account. After that, a new version takes about 20 minutes and mostly runs by itself.

**What you get:** one server in Mumbai that runs the same programs as your computer, with HTTPS, a database copy to S3 every 6 hours, and alarms by email. Expect about ₹3,700 a month for AWS (estimate, [aws.md §5](../aws.md)), plus what you pay Plivo, Sarvam, Anthropic and OpenAI.

**Nothing here has been bought or created for you.** Each step below is yours to do.

## Before you start: have these ready

| What | Where |
|---|---|
| A domain name, for example `yourcompany.in` | any registrar (GoDaddy, Namecheap, Route 53) |
| An AWS account with a card on it, and MFA switched on | aws.amazon.com |
| Plivo Auth ID and Auth Token, an Indian number, KYC and DLT finished | plivo.com |
| API keys: Anthropic (Claude), Sarvam, OpenAI, each with billing on | their websites |
| A mail service with SMTP that may send from your domain | for example Amazon SES, Zoho, Brevo |
| Optional: Razorpay **live** keys, a Firebase project, a Sentry project | their websites |

Make **new** keys for production. Do not reuse a key that was ever pasted in a chat.

## A private test server (no company yet)

You can put Vakta online for yourself before you have a company. Follow all the steps below, with these differences:

- **Step 0:** leave the company details empty.
- **Step 5:** add these two lines to the settings file, with your own phone number(s), separated by commas:
  ```
  ENVIRONMENT=staging
  DIAL_ALLOWLIST=+919876543210
  ```
  The server then rings only these numbers, and test numbers approved in the app.
- **Step 6:** add one more GitHub variable: `TEST_SERVER` = `true`. The GitHub environment is still called `production`.
- Do not add live Razorpay keys. The deploy refuses them.

The website can be opened by anybody who knows its address, so do not share it, and take no real customers.

**Do not use "Launch instance" in the AWS console.** Step 3 makes the server, together with its disk, network, permissions, backups and alarms.

**To go live later, on the same server:** fill in the company details, delete the GitHub variable `TEST_SERVER`, remove the two lines from the settings file, and deploy again.

## 0. Put the code on GitHub

GitHub can only deploy what is on the branch `master`.

1. Fill in your company details in `apps/web-next/src/pages/legal/company.ts` (name, address, phone, email, grievance officer, city). The deploy refuses to run without them.
2. Commit everything, push it, open a pull request to `master` and merge it (ask Claude to do this).
3. On GitHub: **Actions → ci**, the newest run on `master`. It must be green.
4. In that run, open **Summary → Numbers for Terraform**. You need the two numbers in step 3.

## 1. AWS account

1. Sign in at [console.aws.amazon.com](https://console.aws.amazon.com). At the top right choose the region **Asia Pacific (Mumbai) ap-south-1**.
2. Open **CloudShell** (the `>_` icon at the top). It is a terminal in your browser, already signed in.

## 2. Get Terraform and the plan files

On your computer, zip the folder `infra/terraform`. In CloudShell choose **Actions → Upload file** and pick the zip. Then:

```bash
mkdir -p vakta && cd vakta && unzip ../terraform.zip
curl -fsSLo /tmp/tf.zip https://releases.hashicorp.com/terraform/1.15.9/terraform_1.15.9_linux_$(uname -m | sed 's/x86_64/amd64/;s/aarch64/arm64/').zip
mkdir -p ~/bin && unzip -o /tmp/tf.zip terraform -d ~/bin && export PATH=~/bin:$PATH
export TF_DATA_DIR=/tmp/tf-data     # CloudShell's own folder is too small for this
terraform version
```

If `ls` shows a folder `terraform` instead of the `.tf` files, go into it with `cd terraform`.

## 3. Make the server

```bash
# A private place for Terraform's memory (once)
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
aws s3 mb s3://vakta-terraform-$ACCOUNT --region ap-south-1
aws s3api put-bucket-versioning --bucket vakta-terraform-$ACCOUNT --versioning-configuration Status=Enabled

sed "s/CHANGE_ME/$ACCOUNT/" backend.hcl.example > backend.hcl
cp terraform.tfvars.example terraform.tfvars
nano terraform.tfvars                # your email, your GitHub repo and its two numbers; save with Ctrl+O, leave with Ctrl+X

terraform init -backend-config=backend.hcl
terraform plan                       # shows what it would make; costs nothing
terraform apply                      # type yes: from here on AWS costs money
terraform output                     # keep this window: you need these values
```

Open the email from AWS and click **Confirm subscription**, or no alarm will ever reach you. An alarm called `no-backup` comes soon after: that is right, there is no database to copy yet. It stops after the first copy.

## 4. Point your domain at the server

At your domain company, add three **A records**, all with the `server_ip` from step 3:

| Name | Type | Value |
|---|---|---|
| `app` | A | `server_ip` |
| `api` | A | `server_ip` |
| `voice` | A | `server_ip` |

If you use Cloudflare, choose **DNS only** (grey cloud) for all three. Do not add AAAA records. Check after some minutes: `nslookup api.yourcompany.in` must show your server's address. **Do not go on before it does:** the HTTPS certificates depend on it.

## 5. Fill in the settings

1. AWS console → **Systems Manager → Session Manager → Start session** → choose the `vakta-production` server. This is a terminal on the server; there is no SSH.
2. Wait until the server has set itself up, then open an empty settings file:
   ```bash
   sudo -i
   cloud-init status --wait     # must end with "status: done". "error"? see /var/log/cloud-init-output.log
   docker compose version       # must show a version
   umask 077
   nano /opt/vakta/.env.production
   ```
3. Copy everything from `infra/prod/.env.production.example` into it. Replace every `CHANGE_ME`. The comments in the file say where each value comes from. For the made-up passwords run `openssl rand -hex 32` in a second session, once for each.
4. **Save a copy of `ENCRYPTION_KEYS` in your password manager.** Without it, secrets your customers saved cannot be opened again.

## 6. Connect GitHub

In your repository on GitHub:

1. **Settings → Environments → New environment**, name it exactly `production`. Tick **Required reviewers** and add yourself. This is the "are you sure?" button before each deploy. (GitHub offers this button on **public** repositories, and on private ones only with **GitHub Enterprise**. A private repository on the Free plan cannot make an environment at all, and the deploy cannot sign in without one: you need at least **Pro** or **Team**. There it works, but nobody is asked before a deploy: it starts only when somebody presses Run workflow.)
2. **Settings → Secrets and variables → Actions → Variables → New repository variable**:

| Variable | Value |
|---|---|
| `APP_HOST`, `API_HOST`, `VOICE_HOST` | the same three names as in the settings file |
| `AWS_REGION` | `ap-south-1` |
| `AWS_DEPLOY_ROLE_ARN` | `terraform output` → `deploy_role_arn` |
| `AWS_DEPLOY_BUCKET` | `terraform output` → `backup_bucket` |
| `AWS_DEPLOY_DOCUMENT` | `terraform output` → `deploy_document` |
| `AWS_INSTANCE_ID` | `terraform output` → `instance_id` |
| `FIREBASE_WEB_API_KEY`, `FIREBASE_AUTH_DOMAIN`, `FIREBASE_PROJECT_ID`, `FIREBASE_WEB_APP_ID` | only with Firebase sign-in |

None of these are secret.

## 7. First deploy

GitHub → **Actions → deploy → Run workflow**, action **deploy**. It tests, builds the programs, waits for your approval, and then on the server: checks the settings, prepares the database, starts everything and tests it from outside.

If it stops with a message such as `PLATFORM_ADMIN_EMAILS must be set`, correct the settings file (step 5) and run it again. Nothing is half installed.

## 8. After the first deploy

On the server (Session Manager, `sudo -i`, `cd /opt/vakta`):

```bash
scripts/prod/smoke.sh                 # every line must say ok
scripts/prod/backup.sh manual         # a first database copy
scripts/prod/restore.sh --check latest  # and proof that it can be read back
scripts/prod/env-sync.sh push         # a locked copy of the settings in AWS
scripts/prod/dc.sh exec api python -m app.common.email you@yourcompany.in   # does mail arrive?
```

Then, in the app:

- [ ] Sign up with the email in `PLATFORM_ADMIN_EMAILS` and confirm it. You see **Vakta admin**.
- [ ] Fill in the Compliance page, add your Plivo number, publish an agent, and place **one test call to your own phone** (between 9:00 and 21:00). Listen for the sound quality.
- [ ] Talk to the agent in the browser test, and play the recording of your test call.
- [ ] With Razorpay: buy the smallest pack with a real card.
- [ ] With Google Calendar or Sheets: add `https://<API_HOST>/api/v1/integrations/google-sheets/callback` in the Google console.
- [ ] Ask a free service such as UptimeRobot to open `https://<API_HOST>/health/all` every 5 minutes and to email you when it fails. AWS's alarms look at the server, and Vakta itself emails you when calls start to fail ([provider-outage.md](provider-outage.md)); this one notices when customers cannot reach you, **and** when a program behind the website stops: the database, the background jobs (worker and beat, after about 7 minutes) or the voice program. The page only says `ok` or `error`. To see which one it is: `scripts/prod/smoke.sh`, or `scripts/prod/dc.sh logs --tail 50 api` (look for "not everything is working"). During an update it can say `error` for some minutes; that is normal.

## Every later version

**Actions → deploy → Run workflow**, with the branch `master`. Another branch is refused, unless you tick "Allow a branch other than master" (only for an emergency or a rehearsal).

**Update at night, after 21:00 and before 9:00.** Then no campaign runs and few people ring.

What happens, in this order:

1. The new version is downloaded and all checks run. Nothing has stopped yet.
2. A database copy is made. Campaign dialling stops (don't place test calls now).
3. It waits for a moment without calls, 10 minutes at most. **Incoming calls are still answered.**
4. The database gets its changes, the voice program stops, and the new version starts. **Incoming calls in this gap are not answered by the agent.** Expect less than a minute: a rehearsal on a laptop took about 20 seconds, and `deploy.sh` prints the real number (`incoming calls were not answered for … seconds`). Website visitors notice a pause of some seconds.

Only if somebody is still on the phone after those 10 minutes is the gap longer: that call may finish (16 minutes at most), and new callers are not answered meanwhile. One server cannot do without this gap; two servers could ([aws.md](../aws.md), "Promotion triggers").

If the new version is bad, the old one is started again by itself. See [rollback.md](rollback.md).

**Changed a setting?** Edit `/opt/vakta/.env.production`, then install the running version again:

```bash
cd /opt/vakta && scripts/prod/deploy.sh "$(cat state/current_tag)" && scripts/prod/env-sync.sh push
```

**Once a month**, at a quiet time: security updates for the server itself.

```bash
scripts/prod/backup.sh manual && scripts/prod/dc.sh stop beat && scripts/prod/dc.sh stop voice-engine
dnf upgrade -y --releasever=latest && reboot
# two minutes later, in a new session:
sudo -i
cd /opt/vakta && scripts/prod/dc.sh up -d --wait && scripts/prod/smoke.sh
```
