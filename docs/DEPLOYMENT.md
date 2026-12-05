# Deployment guide — one low-cost Indian VM

For the pilot: one Linux virtual machine in an Indian region runs everything with Docker Compose
(`docker-compose.prod.yml`). Everything in the stack is free, open-source software. The only things
you pay for are the VM and, optionally, an email service and off-site backup storage. Decisions: D-138 (backups), D-139 (production stack), D-140 (installable app).

> **Before going live**, see `docs/COMPLIANCE.md`. Several items need a lawyer or accountant.

## 1. What runs where

```mermaid
flowchart LR
    U[Browser / installed app] -->|HTTPS 443| C[Caddy: certificates, security headers, the built React app]
    C -->|/api, /django-admin| B[Django + gunicorn]
    B --> P[(PostgreSQL 17 + pgvector)]
    B --> V[(Valkey: queue + cache)]
    W[Celery worker] --> P & V
    T[Celery beat: reminders, renewals, erasure, retention] --> V
    B & W --> F[(Private files volume)]
    O[Ollama, optional] -.-> B
```

Only Caddy is reachable from the internet (ports 80 and 443). The database and the queue have no
public ports.

## 2. Choose a VM

| Need | Pilot minimum | Notes |
|---|---|---|
| Region | **India** (Mumbai, Hyderabad, Delhi, Bengaluru, Chennai) | Keeps client data in India; lower latency. |
| CPU / RAM | 2 vCPU, 4 GB RAM | 8 GB+ only if you run the optional local AI (Ollama). |
| Disk | 60 GB SSD + room for backups | Case files grow; watch usage on the Plan page. |
| OS | Ubuntu Server 24.04 LTS | Any Linux with Docker works. |

Providers with Indian regions include AWS (Lightsail or EC2, Mumbai/Hyderabad), Microsoft Azure
(Central/South India), Google Cloud (Mumbai/Delhi), Oracle Cloud (Mumbai/Hyderabad; has an "Always Free"
ARM tier), DigitalOcean (Bengaluru) and Indian hosts. **Check current prices yourself**: they change and
are not recorded here. All images used are available for both x86-64 and ARM64.

## 3. First-time setup

Run as a user with `sudo` on the new VM.

```bash
# 1. Updates, firewall, time sync (CERT-In asks for clocks synced to NIC/NPL time servers)
sudo apt update && sudo apt -y upgrade
sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw allow 443/udp && sudo ufw enable
sudo apt -y install chrony
echo "server samay1.nic.in iburst" | sudo tee /etc/chrony/sources.d/india.sources   # confirm the server names in COMPLIANCE.md
sudo systemctl restart chrony

# 2. Docker Engine + Compose plugin (official instructions: docs.docker.com/engine/install/ubuntu)
#    then let your user run docker:
sudo usermod -aG docker $USER && newgrp docker

# 3. Get the code (the repository is private: use a read-only deploy key)
git clone git@github.com:<owner>/advocate-assistant.git /opt/advocate-assistant
cd /opt/advocate-assistant

# 4. Settings: copy the example and fill in EVERY value
cp .env.production.example .env.production
chmod 600 .env.production
nano .env.production
```

In `.env.production`:

* `SITE_DOMAIN`, `FRONTEND_URL`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` - your domain.
* `DJANGO_SECRET_KEY` (`openssl rand -base64 48`), `POSTGRES_PASSWORD` (and the same password inside
  `DATABASE_URL`), `FIELD_ENCRYPTION_KEY` (Fernet key, see the comment in the file).
* `BACKUP_ENCRYPTION_KEY` - make it in step 6 and **store a copy outside the server** (password manager).
  Without it, backups cannot be restored.
* Email (SMTP) details from your email service.
* Razorpay **test-mode** keys and webhook secret until the owner decides to go live.

Point your domain's DNS **A record** (and AAAA if you use IPv6) at the VM's public IP, then:

```bash
# 5. Build and start (first build takes a while: OCR languages and Chromium are installed)
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
docker compose -f docker-compose.prod.yml ps          # every service "running" / "healthy"; migrate "exited (0)"

# 6. Backup key (copy the printed value into .env.production and your password manager), then restart
docker compose -f docker-compose.prod.yml run --rm backend python manage.py backup --new-key
docker compose -f docker-compose.prod.yml --env-file .env.production up -d

# 7. First platform admin (asks for email, name, password)
docker compose -f docker-compose.prod.yml run --rm backend python manage.py createsuperuser
```

Then open `https://<your domain>`, log in as the admin, **turn on two-factor login** (Account page). The
admin console refuses admins without it. Then:

* Admin console → Plans & billing: the platform's legal name, GSTIN, address, SAC code and invoice prefix
  (see COMPLIANCE.md); the real plan prices.
* Razorpay dashboard (test mode): create the plans, put their ids on each plan, and add the webhook
  `https://<domain>/api/v1/payments/webhook/razorpay/` with the same secret as `RAZORPAY_WEBHOOK_SECRET`.
* Research library: import sources (Research → Library admin).
* Optional local AI: `docker compose -f docker-compose.prod.yml --profile ai up -d`, then
  `docker compose ... exec ollama ollama pull <model>`, and in the AI settings set the Ollama address to
  `http://ollama:11434`.

## 4. Backups (D-138)

`manage.py backup` writes an encrypted folder (database dump + private files + checksummed manifest) to
the `backups` volume and keeps the newest 14. Run it every night with cron on the VM:

```bash
crontab -e
# 02:30 every night: backup, then copy off the server
30 2 * * * cd /opt/advocate-assistant && docker compose -f docker-compose.prod.yml run --rm backend python manage.py backup --dir /backups --keep 14 >> /var/log/aa-backup.log 2>&1
```

**Copy backups off the VM** (a backup on the same disk does not survive losing the VM). For example
with `rclone` (MIT licence) to object storage in an Indian region:

```bash
docker run --rm -v advocate-assistant-prod_backups:/backups:ro -v ~/.config/rclone:/config/rclone rclone/rclone \
  sync /backups remote:aa-backups --max-age 72h
```

The files are already encrypted, so the storage provider cannot read them. Also copy the `applogs` and
`caddylogs` volumes weekly if you need logs to survive losing the VM (CERT-In 180 days).

### Restore drill (do it once a month, and before go-live)

```bash
docker compose -f docker-compose.prod.yml run --rm backend python manage.py backup --verify /backups/backup-YYYYMMDD-HHMMSS
docker compose -f docker-compose.prod.yml stop backend worker beat
docker compose -f docker-compose.prod.yml run --rm backend python manage.py restore /backups/backup-YYYYMMDD-HHMMSS --yes
docker compose -f docker-compose.prod.yml up -d
```

`restore` **replaces all current data** (it asks for `--yes`). It checks every checksum first, refuses a
changed file or a wrong key, then applies any newer migrations. Best practice: practise on a second,
throw-away VM.

## 5. Updating

```bash
cd /opt/advocate-assistant
docker compose -f docker-compose.prod.yml run --rm backend python manage.py backup --dir /backups
git pull
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build   # migrations run first ("migrate" service)
docker image prune -f
```

## 6. Day-to-day checks

* `docker compose -f docker-compose.prod.yml ps` and `... logs --tail=100 backend worker`.
* Admin console → Background jobs (failed tools, AI, emails, payment webhooks).
* Free external uptime check on `https://<domain>/api/v1/reference/courts/` (200 = up).
* Disk: `df -h` and `docker system df`.
* OS security updates: `sudo unattended-upgrades` (install the package).

## 7. If something goes wrong

* **Security incident** (a break-in, leaked data, ransomware): follow COMPLIANCE.md section 4. CERT-In
  expects a report **within 6 hours** of noticing; the Data Protection Board and affected people must
  also be told.
* **Lost VM**: create a new VM (sections 2-3), copy the latest backup back into the `backups` volume,
  restore (section 4), and point DNS at the new IP.
