# Satisfactory server on ARM64 with a live SCIM map and a Discord bot

Run a Satisfactory Dedicated Server (v1.0+) on an ARM64 machine, keep the latest save exposed for the Satisfactory-Calculator Interactive Map (SCIM), and show a live status panel in Discord.

Satisfactory's dedicated server is x86_64 only, so on ARM it runs under emulation (FEX). This project does not rebuild that emulated server image. It uses the great [sa-shiro/Satisfactory-Dedicated-Server-ARM64-Docker](https://github.com/sa-shiro/Satisfactory-Dedicated-Server-ARM64-Docker) for the heavy lifting. What lives here is the glue around it: a small CORS file server, a save watcher, the HTTPS wiring, and a Discord bot.

## How it works

The game writes autosaves. A watcher on the host picks the newest save and copies it to `public/current.sav`. Nginx serves that file over HTTPS with the CORS headers SCIM needs. SCIM then loads it straight from a link, and the Discord bot posts that link in a message it keeps up to date.

```
Satisfactory server  ->  SaveGames/*.sav
                              |
                     watch_saves.sh (host)   picks newest save
                              |
                     public/current.sav
                              |
                     Nginx (HTTPS + CORS)
                              |
        https://YOUR_DOMAIN:PORT/current.sav
                              |
   SCIM ?url= loads the live map   <---   Discord bot posts the link
```

The watcher always exports the most recently modified save, whether it is an autosave or a manual one. `ServerSettings*.sav` is ignored.

## Credits

This stands on other people's work, so please respect their licenses:

* ARM64 dedicated server image: [sa-shiro/Satisfactory-Dedicated-Server-ARM64-Docker](https://github.com/sa-shiro/Satisfactory-Dedicated-Server-ARM64-Docker). The `satisfactory-arm64` image and `init-server.sh` come from there and are built from that repo, not copied into this one.
* Interactive map and remote save loading: [SCIM by AnthorNet](https://github.com/AnthorNet/SC-InteractiveMap) and [satisfactory-calculator.com](https://satisfactory-calculator.com). The map is hosted by them. This project only serves a save file that their `?url=` feature can read.
* Emulation layer: [FEX-Emu](https://github.com/FEX-Emu/FEX).
* Satisfactory by Coffee Stain Studios.

The original code here (compose file, nginx config, save watcher, systemd unit, Discord bot) is MIT licensed. See `LICENSE`.

## Requirements

* An ARM64 host running a recent Linux (Ubuntu works well)
* Docker and Docker Compose v2
* `inotify-tools` on the host
* A domain with DNS you control (Cloudflare works nicely), needed for a valid HTTPS certificate that SCIM requires
* The relevant ports opened on the OS firewall and, if you are on a cloud provider, on its security list too

## Setup

### 1. Open the ports

```bash
sudo ufw allow 22/tcp
sudo ufw allow 7777/udp
sudo ufw allow 7777/tcp
sudo ufw allow 8888/tcp     # server API
sudo ufw allow 9443/tcp     # HTTPS for the save, pick any free port
sudo ufw --force enable
```

If your host is behind a cloud firewall or security list, add the same rules there as well.

### 2. Build the ARM64 server image

```bash
git clone https://github.com/sa-shiro/Satisfactory-Dedicated-Server-ARM64-Docker.git server-build
cd server-build
docker build -t satisfactory-arm64 .
cp init-server.sh ~/satisfactory/init-server.sh
```

The build compiles the emulation layer and can take a while (roughly 20 to 40 minutes).

### 3. Create the folders

```bash
mkdir -p ~/satisfactory/{gamefiles,public,config/FactoryGame/Saved/SaveGames}
# the container runs as UID 1000, so it needs to own the game data:
sudo chown -R 1000:1000 ~/satisfactory/gamefiles ~/satisfactory/config
```

Copy `docker-compose.yml`, `nginx.conf`, `watch_saves.sh` and the `discord-bot/` folder into `~/satisfactory/`.

### 4. Get an HTTPS certificate

SCIM only loads saves over HTTPS with a valid certificate. If ports 80 and 443 are already busy on your host, a DNS based challenge avoids the conflict. With Cloudflare:

1. Add an `A` record for your domain pointing at the server IP (DNS only).
2. Create an API token with permission to edit DNS for your zone.
3. Request the certificate:

```bash
sudo mkdir -p /root/cf
printf 'dns_cloudflare_api_token = %s\n' 'YOUR_TOKEN' | sudo tee /root/cf/cloudflare.ini > /dev/null
sudo chmod 600 /root/cf/cloudflare.ini

docker run --rm \
  -v /etc/letsencrypt:/etc/letsencrypt \
  -v /root/cf:/cf:ro \
  certbot/dns-cloudflare certonly \
  --dns-cloudflare --dns-cloudflare-credentials /cf/cloudflare.ini \
  --dns-cloudflare-propagation-seconds 30 \
  -d YOUR_DOMAIN \
  --non-interactive --agree-tos --register-unsafely-without-email
```

Then put your domain in place of `YOUR_DOMAIN` in `nginx.conf`.

### 5. Configure the Discord bot

```bash
cp discord-bot/.env.example discord-bot/.env
# fill in DISCORD_TOKEN, GUILD_ID and SAVE_URL (https://YOUR_DOMAIN:9443/current.sav)
```

Invite the bot with the `bot` and `applications.commands` scopes.

### 6. Run the save watcher as a service

```bash
sudo cp satisfactory-save-watcher.service /etc/systemd/system/
# adjust the paths and User in the unit if you did not use /root/satisfactory
sudo systemctl daemon-reload
sudo systemctl enable --now satisfactory-save-watcher.service
```

### 7. Start it all

```bash
cd ~/satisfactory
docker compose up -d --build
docker ps
```

## Using it

* Join the game: add `YOUR_SERVER_IP:7777` in the in-game Server Manager, claim the server, then create or load a session.
* Open the map: `https://satisfactory-calculator.com/en/interactive-map?url=https://YOUR_DOMAIN:9443/current.sav`
* In Discord: run `/satismapa`. The bot posts one message with server status, some stats pulled from the save, and the live map link, and it refreshes that message on a timer. Running the command again replaces the message. If someone deletes it, the bot simply stops updating until you run the command again.

## Good to know

* The dedicated server pauses itself when nobody is online, so no fresh autosaves appear until someone joins. Turn off auto pause in the server settings if you want it to keep saving while empty.
* `current.sav` is always the newest save by modification time, so be careful not to drop an old save file into the folder and overwrite a fresher state.

