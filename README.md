# Waitwhile booking bot

This bot watches a Waitwhile booking page (set up for **Chrome Hearts New York, Personal Shopping, party of 2**). When a slot that matches your preferences opens, it books it for you and emails you. If the site blocks the automatic booking, it emails you the link so you can book it yourself quickly.

It runs for free on GitHub's computers, so your own computer can be off.

---

## How this store's bookings work (worth reading once)

- **Bookings open exactly 12 days ahead, one half-hour slot at a time.** Each 30-minute slot opens 12 days before it starts. There's no single "drop" at noon. New slots open all through store hours, roughly 11am to 7pm New York time (12pm to 6pm on Sundays).
- **Each slot holds only 3 bookings and fills within minutes.** So the bot checks every 5 seconds while the store is open.
- **Cancellations** can free up a slot at any time. The bot catches those too.
- The store allows **2 bookings per customer per month**.
- The bot picks the **furthest-away date** it can get, unless you change `pick` to `earliest`.

## Things to know before you start

- **How it keeps watching.** GitHub's built-in timer is unreliable: set to every 5 minutes, it really started the bot only 2 to 5 times a day. So each run lasts about 5 hours, checking every 5 seconds during store hours and waiting quietly the rest of the time, then starts the next run itself. GitHub's timer is only a backup to restart it.
- **The site has an invisible Google "are you a robot" check (reCAPTCHA).** The bot doesn't try to get around it. If the site blocks a booking, you get an email straight away with the exact taps to book that slot yourself, and the bot keeps watching.
- **The bot books only once.** After a successful booking, it switches itself off so it can't book twice.

---

## Setup (about 15 minutes, no coding)

You'll need:
- a free GitHub account (https://github.com/signup)
- a Gmail account to send the alert emails (it can be your normal one)

### Step 1: Make your own copy of the bot

1. Sign in to GitHub.
2. Open the bot's page (the link you were sent).
3. Click **Fork** near the top right, then click **Create fork**.
   You now have your own copy at `github.com/YOUR-NAME/waitwhile-bot`. Do all the steps below in **your copy**.

### Step 2: Get a Gmail "app password" (so the bot can email you)

Google won't let the bot use your normal password. It needs a special 16-letter app password instead.

1. Go to https://myaccount.google.com/security and turn on **2-Step Verification** if it isn't already on.
2. Go to https://myaccount.google.com/apppasswords.
3. Type `booking bot` as the name and click **Create**.
4. Google shows a 16-letter password, like `abcd efgh ijkl mnop`. Copy it somewhere for a minute. You'll paste it in Step 3.

### Step 3: Add your private details as "secrets"

Secrets are stored safely by GitHub. Nobody, including people who can see your copy of the bot, can read them.

1. In your copy, click **Settings** (the gear tab at the top).
2. On the left, click **Secrets and variables**, then **Actions**.
3. Click the green **New repository secret** button. Add each row below, one at a time. Type the **Name** exactly as shown, then click **Add secret**.

| Name | What to put in it | Example |
|---|---|---|
| `BOOKING_NAME` | Your full name, for the booking | `Alex Smith` |
| `BOOKING_PHONE` | Your mobile number | `2125551234` |
| `BOOKING_EMAIL` | Your email, for the booking confirmation | `alex@gmail.com` |
| `GMAIL_ADDRESS` | The Gmail account that sends the alerts | `alex@gmail.com` |
| `GMAIL_APP_PASSWORD` | The 16-letter password from Step 2 | `abcdefghijklmnop` |
| `ALERT_EMAIL_TO` | *(optional)* Where alerts go. If you leave it out, they go to `BOOKING_EMAIL`. Separate more than one address with commas. | `alex@gmail.com` |

### Step 4: Choose your preferences

Your preferences live in a file called `config.yaml`. It's already set to **Personal Shopping, party of 2, any day, 11:00 to 18:30, furthest date first, test mode on**. If that's what you want, skip to Step 5.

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

### Step 6: Do a test run

`config.yaml` starts with `test_mode: true`. In test mode the bot opens the booking page and goes as far as the date step, then stops. It never books.

1. Go to **Actions**, then **Booking bot**.
2. Click **Run workflow**, then the green **Run workflow** button.
3. Wait about 2 minutes. You should get an email titled **"[Booking bot] Test run worked"**.
   - Note: test runs only work during store hours (about 10:55am to 7:05pm New York time). Outside those hours the run just finishes without emailing.
   - No email? Click the run, then **watch-and-book**, and read the red lines. Most often a secret name has a typo, or the Gmail app password is wrong.

### Step 7: Switch to real bookings

1. Edit `config.yaml` (Step 4) and change `test_mode: true` to `test_mode: false`.
2. Commit the change.
3. Go to **Actions**, then **Booking bot**, and click **Run workflow** once to start it. From then on it keeps itself running.

---

## The emails you'll get

| Email | What it means | What to do |
|---|---|---|
| **Booked! ...** | You have an appointment. Waitwhile also sends its own confirmation. | Nothing. The bot has switched itself off. |
| **BOOK NOW: (date and time) is open** | A slot opened, but Waitwhile asked the bot to prove it's not a robot, which only a person can do. You get one email per opening. | Follow the 5 taps in the email **right away**. Spots usually go within a minute. |
| **Booking attempt failed** or **The bot hit an error** | Something unexpected happened. The bot keeps trying. | If you keep getting it, look at the Actions tab or ask whoever set this up. |

## How to stop the bot

- **Pause it:** go to **Actions**, then **Booking bot**, click the **⋯** button at the top right, and choose **Disable workflow**. Turn it back on the same way with **Enable workflow**.
- **Stop it for good:** go to **Settings**, scroll to the bottom, and click **Delete this repository**.
- **After a booking** it switches itself off. To look for another appointment, turn it back on with **Enable workflow**.

## If bookings keep getting blocked

Google's robot check is stricter on GitHub's servers than on a home internet connection. If you keep getting "blocked" emails, you can run the same bot on your own computer while it's on:

1. Install Python 3 from https://www.python.org/downloads/.
2. Download your copy (**Code**, then **Download ZIP**) and unzip it.
3. In a terminal in that folder, run:
   ```
   pip install -r requirements.txt
   python -m playwright install chromium
   ```
4. Set your details and start it. On Mac or Linux:
   ```
   export BOOKING_NAME="Alex Smith" BOOKING_PHONE="2125551234" BOOKING_EMAIL="alex@gmail.com"
   export GMAIL_ADDRESS="alex@gmail.com" GMAIL_APP_PASSWORD="abcdefghijklmnop"
   python -m bot.main
   ```
   Each run watches for `minutes_per_run` minutes. The default is 300 minutes (5 hours); change it in `config.yaml` if you like.

## Good to know

- GitHub Actions is free and unlimited for **public** repositories. A private repository only gets 2,000 free minutes a month, and this bot needs far more than that because it watches all day. `config.yaml` holds no personal details, so a public copy is fine. Your secrets stay hidden either way.
- Please use the bot only for your own appointments. It checks politely, every 5 seconds, using the same public information the booking page loads.
- If Chrome Hearts changes its booking page, the bot may stop working until it's updated. You'll get an error email if that happens.
