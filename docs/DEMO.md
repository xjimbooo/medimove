# MediMove: 3-minute demo script

**One line:** MediMove is a hospital inventory system that sees a ward running out before it happens, finds
the stock another ward would throw away, and lets a supervisor move it safely, with every unit on the ledger.

## Before you start (5 minutes ahead)

1. Start the API and wait about 30 seconds until http://localhost:8000/health answers (it trains the
   forecast on start). Then start the web app.
2. Open http://localhost:3000/dashboard as **Supervisor**. Scroll to the **Demo controls** panel and press
   **Restart story at 11 PM**. Wait for "Demo clock: 11:00 pm" (up to a minute: the forecast retrains
   for the new day). Don't press Restart again during the talk.
3. Optional second screen: http://localhost:3000/m/runner on a phone or a narrow window (Ravi's view).
4. Keep the **MediMove forecast** card (where you approve) and the **Demo controls** panel easy to reach.
5. Backup: record a screen video of one full run, in case the laptop or network fails on the day.

## The script

The exact numbers (sets moved, RM saved, run-out time) change a little with the day of the week the demo
clock lands on, because the forecast follows weekly patterns. Read them off the screen; the ones below
are from one run.

| Time | Click | Say |
| --- | --- | --- |
| 0:00 | (Dashboard) | "It's 11 PM. Hospitals run out of basics like IV sets at night, while the ward next door throws the same items away when they expire. Nobody can see both at once. MediMove can." |
| 0:20 | **Ward B gets busy** | "Ward B has had a busy evening: 30 IV sets in 3 hours, six times its normal use. The forecast says Ward B runs out in the early hours (read the time on screen), but the next top-up is at 7." |
| 0:40 | (Point at the suggestion and the red Ward B on the map) | "MediMove found Ward C has IV sets that will expire before Ward C can use them. It suggests moving them from C to B. That fixes the shortage and rescues them from the bin." (Say the number on screen: about 30.) |
| 1:00 | **Why?** on the suggestion (opens Transfers) | "It explains why, and checks that Ward C stays safe: Ward C keeps enough for its own night plus its minimum. It also lists the wards it ruled out. The supervisor decides; the AI only suggests." |
| 1:20 | (Optional) **Make Ward C busy** | "If Ward C suddenly gets busy, MediMove withdraws the suggestion and finds a different, safe donor. It never takes stock from a ward that needs it." |
| 1:35 | **Approve** on the suggestion in the MediMove forecast card | "One click. Ravi, the runner, gets an SMS with the task." |
| 1:45 | **Runner: scan out at Ward C**, then **Runner: into the lift**, then **+10 min** (or use the runner phone screen) | "Ravi scans the shelf QR at Ward C. In the lift there's no signal, so the map shows 'last seen: Lift, Level 3', not 'lost'. Scans made offline are saved on the phone and sent with their real time later." |
| 2:15 | **Runner: scan in at Ward B** | "Scanned in at Ward B: stock moves on the ledger, Ward B is covered until the top-up, and nothing from that lot expires unused." |
| 2:30 | (Point at the ESG scoreboard) | "32 units rescued from expiry, worth RM 144. A shortage avoided. Every decision by a person, every handover scanned, and the ledger matches every balance." |
| 2:45 | Open **AI forecast** | "The forecast is a gradient-boosting model trained on 90 days of usage, scored honestly against a simple rule on 6 weeks it never saw: it is about 10% more accurate." (Read the exact figure on the page; on this demo data it is 5 to 12% depending on the date.) "Behind it is a full IMS: receiving, purchase orders, par levels, stock counts, expiry, and reports." |
| 3:00 | | "MediMove: the right stock, in the right ward, before it runs out." |

## Other situations (Demo controls)

- **Make Ward C busy** before approving: MediMove withdraws Ward C as a donor and finds a safe one.
- **Make Ward A busy**: a surge on a general ward; its forecast jumps and a shortage can appear.
- **Planned bulk transfer**: 20 IV sets Ward A → Theatre. Moved, but not counted as Ward A's demand.
- **Make the run late** after a pick-up scan: the delay alert and SMS go out.

## Likely questions

- **Is the data real?** No. It is simulated (90 days of usage, 30 items, 8 locations), and every screen says so. The rules, ledger and model run for real on it.
- **What if the AI is wrong?** It only suggests. A supervisor approves or rejects with a reason, and a donor ward is never left below its own need plus its minimum.
- **What if the phone has no signal?** Scans wait on the phone (Lift mode) and are sent with their original time; a run that goes quiet shows as "last seen", and a late run alerts the supervisor.
- **How do you know stock numbers are right?** Every change is a movement on the ledger. Balances are only changed with it, and the scoreboard checks they still match.
- **What's next?** Login and audit by user, real hospital data, Claude explanations in plain language, and a photo-based shelf count.
