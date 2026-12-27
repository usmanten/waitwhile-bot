# Booking desk

A small private site for the team that books Chrome Hearts New York appointments for people.

- Tap **Get a link** and text it to someone who wants an appointment. They fill in their own details, and you approve them. Or add a person yourself.
- Tap **Book for (name)**. The store's page opens with that person's details filled in. You pick the time, answer the store's rules and send it yourself.
- The site keeps track of who is waiting and who is booked, and of the store's limits (1 appointment in 2 weeks, 2 in 30 days).
- A slot checker can look for open times and email the team. **It is switched off until Waitwhile agrees to it.** It never books anything.

Customer details live only in the site's private Cloudflare database. They are never in this repository, in logs or in the alert emails.

## Set it up (free)

You need a Cloudflare account and a Gmail account with an [app password](https://myaccount.google.com/apppasswords).

1. In Cloudflare, open **Workers & Pages**, create an application, and connect this GitHub repository. Set the **root directory** to `admin` and the **deploy command** to `npx wrangler deploy`.
2. Open the new `booking-desk` Worker, go to **Settings**, then **Variables and Secrets**, and add these as **secrets**:

   | Name | What to put in it |
   |---|---|
   | `ALLOWED_EMAILS` | Every email that may log in, separated by commas |
   | `GMAIL_ADDRESS` | The Gmail that sends the alerts |
   | `GMAIL_APP_PASSWORD` | Its 16-letter app password |
   | `ALERT_TO` | Optional. Where alerts go, if not to that same Gmail |

3. In the Worker's **Access** tab, choose **Protect this Worker behind Access** for **All traffic**, with a policy that allows the same emails as `ALLOWED_EMAILS`.
4. Open the site's address and log in.

Until steps 2 and 3 are both done, the site refuses everyone.

## Let customers open their form

The login covers the whole site, so customers need one page left open: `/join`. Do this only after step 3 above.

1. In Cloudflare, open **Zero Trust**, then **Access controls**, then **Applications**. Leave the application that is already there alone.
2. Choose **Create new application**, then **Self-hosted and private**, then **Add public hostname**.
3. Enter the site's address (it ends in `workers.dev`), and put `join` in the **Path** box. Never leave the path empty.
4. Add a new policy: action **Bypass**, include **Everyone**. Save it, then create the application.
5. Check it in a private browser window. The site's address followed by `/join` should say "This link doesn't work" without asking you to log in. The site's address by itself should still ask you to log in.

Even if this is set wrong, the rest of the site refuses anyone who isn't logged in with an allowed email.

Each link is for one person. It works once, for 7 days, and you can cancel it. Whoever has the link sees an empty form and nothing else.

## Turn on the slot checker

Only after Waitwhile has said yes. In `wrangler.jsonc`, set `WAITWHILE_AGREED` to `"yes"` and `crons` to `["* 15-23,0 * * *"]`, then deploy. A **Turn on** button appears on the site.

It checks every 30 seconds while the store is open and someone is waiting. It slows down when Waitwhile has trouble, and pauses with an email if Waitwhile refuses.

## For developers

`npm install`, then `npm run dev` to run it on your own computer, or `npm test`. The tests use a pretend Waitwhile and a pretend Gmail.
