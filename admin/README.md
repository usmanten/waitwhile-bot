# Booking desk

A small private site for the team that books Chrome Hearts New York appointments for people.

- Add a person who wants an appointment, with the days and times that work.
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

## Turn on the slot checker

Only after Waitwhile has said yes. In `wrangler.jsonc`, set `WAITWHILE_AGREED` to `"yes"` and `crons` to `["* 15-23,0 * * *"]`, then deploy. A **Turn on** button appears on the site.

It checks every 30 seconds while the store is open and someone is waiting. It slows down when Waitwhile has trouble, and pauses with an email if Waitwhile refuses.

## For developers

`npm install`, then `npm run dev` to run it on your own computer, or `npm test`. The tests use a pretend Waitwhile and a pretend Gmail.
