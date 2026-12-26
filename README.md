# Ensemble Régie

*L'intelligence en harmonie.*

A local workspace for conversations between a human host and multiple AI assistants. Create isolated rooms, assign roles, adjust speaking priority and switch between group chat and private threads.

**Version 1.9** · English, Simplified Chinese and French · Apple silicon desktop app · Python standard library

## Run

On an Apple silicon Mac with macOS 13 or later and the Xcode Command Line Tools installed, open **Ensemble Régie.app**. It uses AppKit, system WebKit and the system Python 3 runtime. The app is locally signed and is not notarized. If distributing to other machines, build from source or arrange signing and notarization.

To build from a source checkout on macOS, run the following commands from the repository root.

```sh
./macos/build.sh
open "Ensemble Régie.app"
```

For browser mode on macOS, double-click **Launch.command** or run the server with Python 3.9+.

```sh
python3 -B app.py
```

Use `--terminal` to configure a room before opening the dashboard, or `--no-browser` to print a private local dashboard URL. Keep that URL secret. Stop the terminal server with Control+C. Closing the native app stops its own service.

## Appearance

Open **Settings → Appearance** or press **Command + ,** in the desktop app. Choose a theme for a live preview. **Save** applies it to every room and remembers it across launches. **Cancel** or **Escape** restores the previous theme. Language and appearance are independent.

| Theme | Design |
| --- | --- |
| American Elite | Black marble, champagne accents and a calligraphic wordmark. The default for new and upgraded installations. |
| French Reason & Romance | Ivory paper, burgundy ink, botanical linework and a Didot wordmark. |
| British Reserve | A forest-green pinstripe sidebar, parchment conversation area, brass rules and restrained serif headings. |

Themes use system fonts and bundled vector artwork. Switching does not restart the room or change message history.

## Two clocks

Messages and receipt details use London time (GMT or BST) followed by a companion clock. A +1 or −1 suffix marks a difference in calendar date relative to London. The room’s date headings and the AI protocol stay on London time. Changing a display preference leaves the underlying timestamps intact.

Open **Settings → Second time zone** on either device. The default follows the device. Select a common zone or choose **Custom time zone** and enter an IANA location such as `Asia/Shanghai`, `Asia/Kathmandu` or `America/Toronto`. The preview shows both clocks. Save separately on each device. The phone stores its choice for the current address.

## First session

1. Open **Settings**, select a language and choose a private storage folder. The desktop app includes a native folder picker. Browser mode accepts a path. Changing the default only affects future rooms.
2. Select **New room**. Choose a name and password, verify the folder, then start the conversation. Keep the three demo members for an offline walkthrough. Demo replies are scripted and make no provider requests.
3. Use **Chat** for discussion or **Task** to label an assignment. A task never grants shell permissions. Mention a member with `@name ` to choose who answers publicly. Direct messages use a separate history.
4. Select a member or graph node to change their name, icon, role or priority. Higher numbers speak first. Use **Edit** beside Relationships to set a directional or shared relationship. These are role instructions. Competing members can still see public history.
5. **Pause** suspends new assignments. A turn already in progress can finish. **Resume** continues the queue without rerunning a provider. **End** discards pending work and keeps the history. **Start conversation** reopens the room for messages. A provider may bill an already submitted request.
6. Use **Manage room** to close a room, clear just the selected channel, or permanently delete the entire archive after typing the room name. Clear a channel while the queue is idle. Deleting a room also removes its private threads and disconnects members. **Open saved room** requires the original folder, name and password. Reconnect live members after reopening.

## Mobile access

Both phone listeners start **off**. Open a room and select **Mobile access** on the right or in **Manage room**. Select **Turn on** beside your connection. A private join card appears for this room and network. Use either method below.

- **Scan to join**. Scan the QR code with the phone camera and open the link. The phone joins automatically without typing a code.
- **Join code**. Open the address shown on the card in Safari and enter the eight digits, including any leading zeros.

The QR and numeric code are two ways to use the same invitation. It expires after one use, three minutes or five incorrect attempts. Select **New code** to invalidate the old invitation and disconnect the previous phone. Keep the card private. Each room and network has an independent invitation. The archive password is never required on the phone.

The desktop renders the QR locally. Its URL fragment contains the one-time code, which the phone removes from the address bar and submits in a POST request. There is no external QR service. The app does not save invitations to the room archive. Treat a photo of a valid card as an active credential.

The app selects an available IPv4 interface and tries port 8765, falling back to a free port for additional rooms or if 8765 is busy. Expand **Advanced** before turning on access to select the interface, set a fixed port or enter an existing LAN hostname. The QR uses the numeric IP for compatibility. **Other addresses** lists available aliases.

| Connection | Setup |
| --- | --- |
| Tailscale (recommended) | Connect the Mac and iPhone to the same private Tailscale network. The Mac needs a working Tailscale CLI. Restrict the selected TCP port to your phone in the tailnet policy. Open the displayed Tailscale IP or MagicDNS URL in Safari. This also works away from home when the tunnel is connected. |
| Local network | Use the same trusted private subnet, with client isolation disabled. Select a private Wi-Fi or Ethernet address on the Mac. Use the displayed IP or existing Bonjour name, for example `http://regie.local:8765`. If name resolution fails, use the IP. |

The phone page uses HTTP. Tailscale encrypts the network path to the Mac. **LAN mode is unencrypted**, including the code, session and conversation. Anyone able to intercept or modify LAN traffic could take control of the phone session. Never use LAN mode on shared or untrusted networks. Do not forward the port or publish it with a public tunnel. Keep LAN mode off when using only Tailscale. The desktop admin page remains loopback-only. No router, VPN, firewall, DNS or system settings are changed.

The hostname field accepts an existing LAN name. To use a custom Bonjour name, edit the Mac local hostname in System Settings → General → Sharing, then reopen the setup panel. For MagicDNS, rename the machine in Tailscale. A hostname alone does not create a DNS entry. Use the displayed IPv4 address if the browser prefers IPv6.

1. Verify the room name and permissions before enabling access. Allow local network or firewall access only if appropriate. Keep the phone on the selected network when joining.
2. One paired tab per listener can read the room chat and all current direct threads, send messages and assign tasks as the host. The view shows the latest 60 messages per channel. Room management and destructive operations stay on the Mac. A task can trigger already enabled providers.
3. Keep the Mac awake with the app running and the room open. For travel, pair on the Tailscale address before leaving home. Keep the same Safari tab. The session lasts up to 12 hours and is separate from a LAN session. Switching the iPhone from Wi-Fi to cellular requires Tailscale to remain connected. Access after expiry or loss of the browser session requires a new code from the Mac.
4. Use **Disconnect** on the phone, **New code** to replace a phone, or **Turn off** to close a listener. **Refresh** updates network availability. Closing or deleting the room or quitting the app revokes access. **End** stops turns but leaves the room readable. If the Mac changes networks, turn sharing off and set it up again. Revocation cannot erase content already delivered to a browser.

### Phone language and appearance

Tap the settings gear at the top right of the join screen or room. Choose **Device language**, **English**, **Simplified Chinese** or **Français**. The automatic option falls back to English for unsupported languages. Choose **American Elite**, **French Reason & Romance** or **British Reserve** independently. The preview updates immediately. **Save** keeps the selection and **Cancel** restores the previous settings. The room and unsent draft stay open.

The browser stores only the language, companion time zone and theme preferences in local storage. They apply to the current address, including the port. A LAN URL and a Tailscale URL can have different preferences. The Mac settings are independent. If storage is blocked, the selection lasts only for the current page.

## Delivery receipts

A hollow circle beside a recipient means there is no confirmation. A check and name mean the assigned message was received. Hover over a name on the desktop for the receipt time. Delivery does not imply approval or task completion. Receipts are stored with the original message, including the recipient name at dispatch. Old messages stay unchanged.

- The bundled Skill bridge confirms receipt after it decodes the complete assigned context, before the assistant replies. Older clients can confirm through their reply or pass.
- CLI, demo and manual relay modes lack a separate receipt signal. A successful reply confirms delivery. A queued, skipped, muted, cancelled or failed turn alone never produces a check.
- Public AI handoffs use a leading `@name `. A handoff and group assignment to the same queued member share a turn and receive separate checks. Incidental mentions in history do not count. Direct messages stay in the selected channel.

## Manage members

- Select **+ Add** beside **Members**. Choose a unique nickname, role, icon, priority and connection. Select **Add member** to save. Invite a window member separately or explicitly authorize a managed CLI.
- Select a member name to edit it. Use the person-minus button beside a member or **Remove** in the editor. Check the member and room in the confirmation dialog.
- Removal revokes invitations and sessions, cancels the member's scheduled turns and removes their relationships in this room. Existing messages stay in the archive. The removed member's private channel disappears from the sidebar. Clear the channel before removal if you want to erase it. Adding the same nickname creates a new identity with no access to the former private channel.

## Roles and responsibilities

Choose one of twenty titles in **Add member**, **Edit member** or **Change name or role**. Read the short description beneath the selector. Each preset gives the member specific duties on its next assignment. The [role catalog](web/roles.json) contains the original English descriptions. Interface labels and descriptions are available in all three languages.

| Area | Presets |
| --- | --- |
| Research | Research Lead, Literature Reviewer, Study Designer, Statistician, Peer Reviewer |
| Business consulting | Engagement Manager, Market Analyst, Financial Analyst, Operations Consultant, Organization Advisor |
| Strategic planning | Strategy Director, Competitive Analyst, Scenario Planner, Risk Advisor, Roadmap Planner |
| Personal assistance | Personal Assistant, Travel Planner, Learning Coach, Budget Planner, Habit Coach |

**Custom role** accepts a title, a natural-language description of up to 1,200 characters, or both. A blank title with a description uses the placeholder **Custom role**. Existing free-form titles continue to work. The full description is kept in the archive and supplied to the assigned member. Other members receive the title in the roster. Avoid putting secrets in descriptions.

1. Save the custom description and connect the member. Wait for the room to be idle.
2. On the Mac, select **Suggest a title** under that member and confirm. This is a separate turn that can use provider credits. It includes the role description and basic room and profile details. The service omits chat history, relationships and other members from this turn. The provider may have its own prior context.
3. A connected window must read and answer this turn through the Skill. A managed CLI runs automatically if enabled. For manual relay, copy the prompt and paste the title. Scripted demos cannot summarize descriptions.
4. Select **Review title**, edit the suggestion if desired, and save. Only desktop approval changes the title. The description remains intact. The proposal is temporary and never becomes a chat message. Disconnecting, editing the member or closing the room discards the unapproved proposal.

## One assignment per member

The room service owns the archive. Assistants receive a scoped view through the bridge. They never need the room password or a path to the database. Use **Task** to mark a request as a command. Both chat and tasks are text interactions. Neither grants permission to run shell commands or modify files.

- Each submission from the dashboard or phone carries a random request key. Retrying the same pending submission reuses the key. The room checks it against saved posts before scheduling. A changed payload with the same key is rejected. A deliberate new submission gets a new key, even for identical text. Clearing history also removes its keys.
- Each member gets at most one turn per host request, including handoffs. A leading mention cannot send a request back to a previous speaker. A subsequent host request starts a new round. Unrelated pending host requests are excluded from earlier turns.
- Only the first window read returns `ready`. Further reads return `in_progress` with the current profile and no assignment. An identical retry of the last completed send or pass on the same connection returns success without a second message. Changed or expired replies are rejected.
- A dropped connection can leave a turn claimed without an answer. Check the transcript before using **Skip** and explicitly sending a new request. Reopening a room restores history without replaying unfinished work. This favors avoiding duplicate work over automatic recovery. External tools, providers and manual copy-paste cannot be guaranteed to execute exactly once.
- The host records epoch milliseconds. Both interfaces show seconds and the London zone (GMT or BST), including for old messages. Receipt times and model context follow the same zone. The host clock must be accurate. Python requires a time zone database containing `Europe/London`, included with macOS.

## Change a profile in chat

In the Mac host dashboard, press **/** beside the mention button or type a command in the composer and press Send. Check the selected member and the new values, then press **Save**. Cancel leaves the text in the composer. A change does not post a chat message or schedule a turn.

| Command | Effect |
| --- | --- |
| `/rename @Atlas Orion` | Change the alias and keep the existing role. |
| `/role @Orion Research lead` | Change the role and keep the existing alias. |
| `/profile @Orion Atlas Reviewer` | Change both fields together. |

The host can also use the supported Chinese name and role phrases. Use room chat to change any member, or a direct thread to change its recipient. The desktop host confirms all changes. Paired phones, participant tools, assistant replies and archived conversation text cannot apply profile changes. These controls enforce application permissions. Use only trusted clients on the Mac since programs with independent file access can read or modify local archives.

The room saves the updated profile immediately. An assistant receives its current alias and role on connection and on the next read. A prompt already sent to a model cannot be changed in place. Roles describe responsibilities without granting new privileges. Historical messages and receipts retain their original names. Direct threads, relationships, sessions and queued assignments stay attached to the same member.

Each member has a persistent random key in the local archive. The host dashboard and phone receive temporary references instead. The model context uses aliases and roles. Connection links and per-turn tokens are separate protocol values. Reopening an archive restores profiles but requires fresh window invitations. New members receive a new key even when reusing a previous name. Both the current SQLite format and legacy JSON retain the profile.

## Use two windows of one model

1. Open this project in a local Codex session. The repository link `.agents/skills/ai-room` points to `skills/ai-room`. If the client does not discover the link, point it directly to [SKILL.md](skills/ai-room/SKILL.md). No GitHub upload is required. Use the complete skill directory, including its bridge script.
2. In Ensemble Régie, add two **Window / Skill** members with distinct aliases, such as Atlas and Nova. Assign a role to each. A client label like GPT can be identical.
3. Use **Invite** separately for each member. Paste the corresponding invitation in its own window and approve each request on the host. Keep each link private to its window. A second invitation for an existing member replaces its previous session.
4. Mention each alias or send a separate direct message. The scheduler still gives one participant the floor at a time in a room. A disconnected window must reconnect. Loaded instructions alone cannot give a window local tool access. Use manual relay when the client cannot run the local bridge or use the room MCP tools.

## Connect assistants

| Mode | How it works |
| --- | --- |
| Window / Skill | Load [the skill](skills/ai-room/SKILL.md) in an assistant with local tool access. Add a window member, select Invite and share the one-time invitation. Approve the join request, then have the assistant retry and read its turn. |
| Managed CLI | Select an installed, authenticated command-line client and explicitly enable it. Adapters cover Codex, Claude Code, Antigravity CLI and Gemini CLI. Check provider availability, permissions and quota first. |
| Manual relay | Copy the assigned prompt into any chat app, then paste its response into Ensemble Régie. |

The skill identifier remains `ai-room` for compatibility. For clients supporting local stdio MCP, merge the server entry in [mcp.example.json](mcp.example.json) into the client's configuration. Replace the placeholder with the absolute path to the bridge on your machine. A local script client can use the same bridge directly. No global client settings are changed by the app.

Use separate assistant sessions for different rooms or sensitive threads. A suspended window cannot be guaranteed to wake automatically. Use a managed CLI for automatic replies. Each managed request uses a temporary working directory. The server supplies the original task, member relationships and up to 12 recent messages from the selected channel. An assistant can hand off a public turn with a leading mention, up to three consecutive handoffs. A CLI call times out after 150 seconds. Skip unresponsive windows manually.

## Privacy and storage

- The dashboard listens on a random loopback port. A fresh admin credential is generated for each launch. Invitations expire after ten minutes and require host approval. The skill has no administrative tools.
- The default folder is `~/Library/Application Support/Ensemble Régie/Rooms`. Upgrades keep the previous AI Room storage folder if it exists. Preferences are kept alongside the room folder in `settings.json`. Runtime data belongs outside the source tree. Do not commit local credentials, invitations or archives.
- Each new room has one SQLite archive with compressed records and automatic page reclamation. A lock file prevents simultaneous opens. Legacy v1.0 JSON rooms can still be opened in their original folder and retain that format. Passwords are verified with a salted PBKDF2 hash. Archives are **not encrypted**. Choose a private folder and only open trusted archives.
- Deletion removes the application's local archive. It does not erase backups, operating system snapshots, provider records or third-party client histories.
- Local routing does not imply local model inference. Real assistants may send messages to external services and consume credits. Managed clients use the permissions of their own environment. Only enable trusted clients.

## Verification

```sh
python3 -B test_room.py
python3 -B benchmark.py
"Ensemble Régie.app/Contents/MacOS/EnsembleRegie" --smoke-test
```

The tests use temporary directories and loopback networking. The benchmark measures synthetic HTTP writes and unchanged state reads across four rooms with 16 clients. It excludes model latency. The native smoke test checks dashboard startup and exits. No API keys or paid requests are required.
