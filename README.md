# Waitwhile slot alert bot

This bot watches a Waitwhile booking page (set up for **Chrome Hearts New York, Personal Shopping, party of 2**). The moment a slot that matches your preferences opens, it emails you the date, the time and the exact taps to book it. You book it yourself on your phone.

It runs for free on GitHub's computers, so your own computer can be off.

> Why doesn't it book for you? Waitwhile shows a "verify you're not a robot" box to automated browsers, and only a person can tick it. So the bot does the watching, which is the hard part, and you do the last few taps. (Automatic booking is still in the code: set `auto_book: true` in `config.yaml` if you ever want to try it.)

---

## How this store's bookings work (worth reading once)

- **Bookings open up to 12 days ahead**, in 30-minute slots during store hours (about 11am to 7pm New York time, 12pm to 6pm on Sundays). New slots don't open at one fixed time each day.
- **Each slot holds only 3 bookings and fills within minutes.** Spots that free up (a cancellation, or someone who didn't finish booking) usually go again within a minute. So the bot checks every 5 seconds while the store is open, and you need to act fast when an email arrives.
- The store allows **2 bookings per customer per month**.
- When several slots open at once, the email lists the **furthest-away date** first, unless you change `pick` to `earliest`.

## Things to know before you start

- **How it keeps watching.** GitHub's built-in timer is unreliable: set to every 5 minutes, it really started the bot only 2 to 5 times a day. So each run lasts about 5 hours, checking every 5 seconds during store hours and waiting quietly the rest of the time, then starts the next run itself. GitHub's timer is only a backup to restart it.
- **One email per opening.** You get an email when a slot goes from full to open. If it fills up and opens again later, you get another one (at most one every 2 minutes for the same slot).
- **Turn on notifications** for the alert email on your phone, with sound. Speed matters.

---

## Setup (about 10 minutes, no coding)

You'll need:
- a free GitHub account (https://github.com/signup)
- a Gmail account to send the alert emails (a new one just for this is a good idea)

### Step 1: Make your own copy of the bot

1. Sign in to GitHub.
2. Open the bot's page (the link you were sent).
3. Click **Fork** near the top right, then click **Create fork**.
   You now have your own copy at `github.com/YOUR-NAME/waitwhile-bot`. Do all the steps below in **your copy**.

### Step 2: Get a Gmail "app password" (so the bot can send email)

Google won't let the bot use your normal password. It needs a special 16-letter app password instead. Do this while signed in to the Gmail account that will **send** the alerts.

1. Go to https://myaccount.google.com/security and turn on **2-Step Verification** if it isn't already on.
2. Go to https://myaccount.google.com/apppasswords.
3. Type `booking bot` as the name and click **Create**.
4. Google shows a 16-letter password, like `abcd efgh ijkl mnop`. Copy it somewhere for a minute. You'll paste it in Step 3.

### Step 3: Add the email details as "secrets"

Secrets are stored safely by GitHub. Nobody, including people who can see your copy of the bot, can read them.

1. In your copy, click **Settings** (the gear tab at the top).
2. On the left, click **Secrets and variables**, then **Actions**.
3. Click the green **New repository secret** button. Add each row below, one at a time. Type the **Name** exactly as shown, then click **Add secret**.

| Name | What to put in it | Example |
|---|---|---|
| `GMAIL_ADDRESS` | The Gmail account that **sends** the alerts | `slotbot@gmail.com` |
| `GMAIL_APP_PASSWORD` | The 16-letter password from Step 2 | `abcdefghijklmnop` |
| `ALERT_EMAIL_TO` | Who **receives** the alerts. Separate more than one address with commas. | `alex@gmail.com, sam@gmail.com` |

To change one later, click the pencil next to it on the same page and paste the new value.

*Only needed if you turn on `auto_book`:* `BOOKING_NAME`, `BOOKING_PHONE` and `BOOKING_EMAIL`, the details that go on the booking form.

### Step 4: Choose your preferences

Your preferences live in a file called `config.yaml`. It's set to **Personal Shopping, party of 2, any day, 11:00 to 18:30**. If that's what you want, skip to Step 5.

**Easiest way to change it: edit it on the GitHub website.**
1. In your copy, click `config.yaml`, then click the pencil icon ✏️.
2. Change the values. The notes in the file (lines starting with `#`) explain each one.
   - `days: [sat, sun]` means weekends only.
   - Times use the 24-hour clock in New York time, so `"14:00"` is 2pm.
   - `date_window` lets you say "not before" or "not after" a date, like `from: "2027-01-05"`.
3. Click **Commit changes**, then **Commit changes** again.

**Or use the setup wizard** (needs Python on your computer):
1. Click the green **Code** button, then **Download ZIP**, and unzip it.
2. Open a terminal in that folder and run `python setup.py`. Answer the questions.
3. It creates a new `config.yaml`. Upload it to your copy: click **Add file**, then **Upload files**, drag it in, and click **Commit changes**.

### Step 5: Turn the bot on

1. In your copy, click the **Actions** tab.
2. If you see a message about workflows in forked repositories, click **I understand my workflows, go ahead and enable them**.
3. Click **Booking bot** on the left. If there's a yellow banner saying scheduled workflows are disabled, click **Enable workflow**.

### Step 6: Do a test run (optional)

1. Edit `config.yaml` and set `test_mode: true`.
2. Go to **Actions**, then **Booking bot**, click **Run workflow**, then the green **Run workflow** button.
3. Wait about 2 minutes. You should get an email titled **"[Booking bot] Test run worked"**. (Test runs only work between about 10:55am and 7:05pm New York time.)
   - No email? Click the run, then **watch-and-book**, and read the red lines. Most often a secret name has a typo, or the Gmail app password is wrong.
4. Set `test_mode: false` again.

### Step 7: Start watching

1. Make sure `config.yaml` says `test_mode: false`.
2. Go to **Actions**, then **Booking bot**, and click **Run workflow** once. From then on it keeps itself running.

---

## The emails you'll get

| Email | What it means | What to do |
|---|---|---|
| **OPEN NOW: (date and time)** | A slot that fits your preferences just opened. If several opened together, the others are listed too. | Follow the 5 taps in the email **right away**. Spots usually go within a minute. Before the last tap, check the form shows the right date and time. The last button should say **Schedule booking**. If it says **Join the line**, no time was picked: go back and pick the time. |
| **The bot hit an error** | Something unexpected happened. The bot keeps trying. | If you keep getting it, look at the Actions tab or ask whoever set this up. |

## How to stop the bot

The bot keeps itself running, and GitHub's backup timer restarts it every so often, so cancelling a run on its own isn't enough. To stop it fully:

1. Go to **Actions**, then click **Booking bot** on the left.
2. Click the **⋯** button at the top right and choose **Disable workflow**. This stops the backup timer and stops runs from starting each other.
3. If a run is still going (yellow dot), click it and click **Cancel workflow**.

A cancelled run never starts another one by itself, but the backup timer can, which is why step 2 matters.

**To start it again:** on the same page, click **Enable workflow**, then **Run workflow**, then the green **Run workflow** button.

**Stop it for good:** go to **Settings**, scroll to the bottom, and click **Delete this repository**.

## Running it on your own computer

You can run the same bot on a computer while it's on:

1. Install Python 3 from https://www.python.org/downloads/.
2. Download your copy (**Code**, then **Download ZIP**) and unzip it.
3. In a terminal in that folder, run:
   ```
   pip install -r requirements.txt
   python -m playwright install chromium
   ```
4. Set the email details and start it. On Mac or Linux:
   ```
   export GMAIL_ADDRESS="slotbot@gmail.com" GMAIL_APP_PASSWORD="abcdefghijklmnop" ALERT_EMAIL_TO="alex@gmail.com"
   python -m bot.main
   ```
   Each run watches for `minutes_per_run` minutes (default 300, which is 5 hours).

## Good to know

- GitHub Actions is free and unlimited for **public** repositories. A private repository only gets 2,000 free minutes a month, and this bot needs far more than that because it watches all day. `config.yaml` holds no personal details, so a public copy is fine. Your secrets stay hidden either way.
- Please use the bot only for your own appointments. It checks politely, every 5 seconds, using the same public information the booking page loads.
- If Chrome Hearts changes its booking page, the bot may stop working until it's updated. You'll get an error email if that happens.
