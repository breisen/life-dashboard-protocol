# Pairing

A receiver can let a user connect a phone by scanning one QR code. The code is a link that carries the receiver's webhook address and a signing secret. The app shows what the code will change, saves it when the user taps **Pair**, and sends a signed [test ping](transport.md#test-ping) right away, so the receiver knows it worked.

The [Home Assistant integration](https://github.com/owen282000/life-dashboard-ha) and the [Life Dashboard Stack](https://github.com/owen282000/life-dashboard-stack) hand out these codes. The [Android app](https://github.com/owen282000/life-dashboard-companion-app) and the [iOS app](https://github.com/owen282000/life-dashboard-companion-app-ios) read them. This page is the whole format: a receiver can build a code in any language without a library. Pairing is not tied to the Life Dashboard apps: the fragment of the link is the standard, and another sender reads the same fragment behind a landing page of its own, see [Landing pages](#landing-pages).

Pairing is an optional part of the protocol. The requirements on this page apply to a receiver that hands out pairing codes and to a sender that reads them, in addition to the ones in [Conformance](README.md#conformance). They are the sentences with MUST, SHOULD or MAY in capitals, and they stand in five sections: [The link](#the-link), [Fields](#fields), [Encoding](#encoding), [The secret](#the-secret) and [Landing pages](#landing-pages) are the format, and [What a receiver shows](#what-a-receiver-shows) is what a receiver does around it. The other sections hold no requirement: they describe what the Life Dashboard apps and their landing page do with a link today, and the text the apps show can change in any app release.

## Contents

- [What a code does](#what-a-code-does)
- [The link](#the-link)
- [Fields](#fields)
- [Encoding](#encoding)
- [Why the fragment](#why-the-fragment)
- [How the app reads a link](#how-the-app-reads-a-link)
- [The secret](#the-secret)
- [On the phone](#on-the-phone)
- [After Pair: the test ping](#after-pair-the-test-ping)
- [Landing pages](#landing-pages)
- [The landing page](#the-landing-page)
- [iOS](#ios)
- [What a receiver shows](#what-a-receiver-shows)
- [Test vector](#test-vector)

## What a code does

A code carries an address and a secret. Nothing in it changes what the phone sends.

- It adds one webhook address and the secret to sign requests to it with, in the sections the code allows and the user leaves switched on.
- It never picks data types or a schedule. Which data is sent, and when, stays the user's choice in the app.
- It never touches other addresses. Each keeps its own secret and headers. An address added by pairing starts without custom headers, so an API key typed for another receiver never reaches the host of a scanned code.
- It does not change the payload. Every receiver gets the same signed JSON ([payload.md](payload.md)).
- Nothing is saved until the user taps **Pair**.

## The link

A pairing code is an `https` link with every value after the `#`. The part after the `#`, the fragment, is what this page standardises, and it is the same for every sender:

```
v=1&url=<address>&secret=<secret>&name=<name>&sources=<sources>
```

The part before the `#` says which sender opens the code. For the Life Dashboard apps it is this landing page:

```
https://owen282000.github.io/life-dashboard-companion-app/pair#v=1&url=<address>&secret=<secret>&name=<name>&sources=<sources>
```

The apps read the same fragment behind their own scheme as well:

```
lifedashboard://pair#v=1&url=<address>&secret=<secret>
```

A receiver MUST put the `https` form in a QR code. A phone camera knows what to do with an `https` link: on Android it opens the app directly (an App Link verified for `owen282000.github.io` with the path prefix `/life-dashboard-companion-app/pair`), and without the app it opens the [landing page](#the-landing-page). The address belongs to the Life Dashboard apps, not to the format: they read it for as long as they read `v=1`, and another sender has an address of its own, see [Landing pages](#landing-pages).

The `lifedashboard://` form is for a button on a web page that is already open on the phone; it does nothing when the app is not installed. It hands the secret to whichever app on the phone claims the scheme, see [security.md](security.md#the-pairing-link), so prefer the `https` form and the in-app scanner.

## Fields

| Field | Required | Value |
|---|---|---|
| `v` | yes | `1`, the format version. A code MUST carry `v=1`. The apps refuse any other value, and a code without `v`: "This code was made by a newer version. Update the app and scan again." |
| `url` | yes | The webhook address the app posts to: an absolute `https://` or `http://` URL with a host, at most 2048 characters, with no whitespace and no comma. |
| `secret` | yes | The HMAC signing secret, used as text. Not empty, at most 512 characters, no whitespace. See [The secret](#the-secret). |
| `name` | no | What the confirmation sheet calls the receiver: "Example Health wants to receive your data at:". Control characters are removed, spaces at either end trimmed, and it is cut at 64 characters. Without it the sheet says "A receiver wants your data at:". It is a claim, not an identity: the sheet always shows the host of `url` next to it. |
| `sources` | no | The sections the receiver accepts, comma separated: `health_connect`, `screen_time`. Absent, or there with an empty value, means both. A value the reader does not know is skipped. When values are there and the reader can send none of them, the code is refused. |

A code MUST keep `url` and `secret` within the limits above, since the apps refuse a code that breaks them. Field order does not matter. Fields the app does not know are ignored, so a newer generator can add one without breaking older apps. A field that appears twice keeps its last value.

`sources` names sections of the Android app. `health_connect` is the Health section on both platforms, also on iOS where the data comes from Apple Health. For a sender that is not a Life Dashboard app the two values mean the same two kinds of payload: `health_connect` its health payloads, whatever `source` it sends them with, and `screen_time` its Screen Time payloads.

The three cases of `sources` are not the same. No `sources`, or `sources=`, allows both sections. `sources=health_connect%2Csomething_new` allows the Health section, and the unknown value is skipped. `sources=something_new`, or `sources=screen_time` on an iPhone, names nothing the app can send, and the code is refused: "This receiver does not accept anything this app can send." So a code that an iPhone has to read MUST allow `health_connect`: leave `sources` out, or include that value.

There is no field for a phone label or a user. A receiver that tells phones apart puts that in `url`, as the Stack does with `/webhook/<label>`, for example `https://health.example.com/webhook/7f3c9a2e5b`. Such a path is a routing key, not a credential: make it hard to guess, and give every person their own secret, since the signature does not cover the URL ([security.md](security.md#one-secret-per-person)).

## Encoding

A code MUST percent-encode each value so that none of the characters the fragment uses as separators is left as it is: `&`, `=`, `#`, `+`, `,` and space, and also `:`, `/` and `?`. Python's `urllib.parse.quote(value, safe="")` and JavaScript's `encodeURIComponent(value)` both do that; `encodeURIComponent` leaves a few more characters (`!'()*`) as they are, which the apps decode either way, so the two can give different links for the same secret. Write each field as `key=value` and join them with `&`.

- The app splits the fragment on `&`, then each part on its first `=`, and decodes after. An encoded `&` or `=` inside `url` therefore never ends a field, so an address with a query string such as `?user=42&key=abc` survives.
- A space is `%20`. Do not use form encoding (`URLSearchParams`, or `urlencode` without `quote_via=quote`), which writes a space as `+`. The apps read `+` as a plus sign, because a secret can contain one.
- The comma between `sources` values is encoded too: `health_connect%2Cscreen_time`.
- The apps trim whitespace from the decoded `url` and `secret`, and refuse them when whitespace is left inside.

In Python:

```python
from urllib.parse import quote, urlencode

PAIR_PAGE = "https://owen282000.github.io/life-dashboard-companion-app/pair"

def pairing_link(webhook_url, secret, name=None, sources=None):
    fields = {"v": "1", "url": webhook_url, "secret": secret}
    if name:
        fields["name"] = name
    if sources:
        fields["sources"] = ",".join(sources)
    return PAIR_PAGE + "#" + urlencode(fields, quote_via=quote, safe="")
```

In JavaScript:

```js
const PAIR_PAGE = "https://owen282000.github.io/life-dashboard-companion-app/pair";

function pairingLink(webhookUrl, secret, { name, sources } = {}) {
  const fields = [["v", "1"], ["url", webhookUrl], ["secret", secret]];
  if (name) fields.push(["name", name]);
  if (sources) fields.push(["sources", sources.join(",")]);
  return PAIR_PAGE + "#" + fields.map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
}
```

## Why the fragment

A browser never sends the part after the `#` to a server ([RFC 3986, section 3.5](https://www.rfc-editor.org/rfc/rfc3986#section-3.5)). When a code is opened in a browser, on a phone without the app or on an iPhone, the landing page loads from GitHub Pages, but the fragment is not part of that request. The secret never reaches GitHub Pages, a proxy or an access log. Every value is in the fragment, the version included, so the link itself has no query.

That is not the same as the secret staying on the phone. The browser itself can keep the link: a link opened in a browser can end up in its history, and in history that the browser syncs to an account. Scanning inside the app keeps it out of the browser altogether. Treat a code that was opened in a browser like a password that was typed into one, and rotate it when in doubt.

## How the app reads a link

Both apps read a scanned or opened link the same way ([PairingLink.kt](https://github.com/owen282000/life-dashboard-companion-app/blob/1.36.0/app/src/main/java/com/owen282000/lifedashboard/PairingLink.kt), [PairingLink.swift](https://github.com/owen282000/life-dashboard-companion-app-ios/blob/1.15.0/LifeDashboardCompanion/Models/PairingLink.swift)):

1. Trim the text and split it at the first `#`, by hand. URL parsers decode the fragment, which would turn an encoded `&` into a separator, and refuse a literal space that a link copied from an address bar can carry.
2. Check the part before the `#`. It is a pairing link when it is `https://owen282000.github.io/life-dashboard-companion-app/pair` (host and path compared without case, trailing `/` ignored) or `lifedashboard://pair` (also `lifedashboard:pair`). Anything else is not a pairing link: the scanner says so and keeps looking, and a link opened from outside the app is ignored without a message.
3. Without a fragment the code is refused as incomplete.
4. Split the fragment into fields, decode, and check `v`, then `url` and `secret`, then `sources`, in that order. The first failure decides the message.

| The app says | Cause |
|---|---|
| "That is not a Life Dashboard pairing code." | Not one of the two link shapes. Only the scanner shows it, and it keeps looking. |
| "This code was made by a newer version. Update the app and scan again." | `v` is not `1`, or is missing. |
| "This code is missing its address or its secret." | No fragment, no `url` or `secret`, an address that is not a valid `http://` or `https://` URL, whitespace or a comma in it, or a value over its limit. |
| "This receiver does not accept anything this app can send." | `sources` has values, and the app can send none of them. |

The iOS app also refuses an address with a user name or password in it (`https://user@host`) or a host that is not ASCII. Keep both out of `url` for every platform.

## The secret

The secret is the only thing that proves where a request comes from, and it proves this much: from someone who holds the code. That is the phone that scanned it, and anyone else who saw it.

- A receiver that generates a secret MUST take at least 32 bytes from a cryptographically secure random generator (R27). The integration and the Stack use `secrets.token_hex(32)`, 64 hex characters. `secrets.token_urlsafe(32)` or `crypto.randomBytes(32).toString("base64url")` work as well. Versions 1.0 and 1.1 asked for at least 128 bits here.
- Keep it within what the apps accept: at most 512 characters and no whitespace. Printable ASCII avoids every encoding question.
- The app uses it as text: the HMAC key is its UTF-8 bytes. A secret that looks like hex or base64 is not decoded ([transport.md](transport.md#signature)).
- Give every person their own secret. A separate address is not enough: the signature does not cover the URL, so whoever holds a secret can sign data for every address that accepts it. Several phones of one person may share a secret. Each still gets a code of its own, with a `url` of its own, where the receiver uses `sequence` (R32).
- A receiver MUST NOT log the link or the fragment. The fragment is not in a web server's access log by design; keep it out of application logs too.
- Let users rotate it: a new secret makes a new code, and scanning that code replaces the old secret on the phone.

## On the phone

The user scans the code in the app (**Scan a pairing code** in the setup, or under **Add destination**), or opens the link with the phone's camera. Both end on one confirmation sheet:

- **Who and where.** The name from the code and the host of `url` (with its port), with the full address under it. The host comes from `url`, so a code cannot claim one address and send to another.
- **Sections.** On Android a switch per section that `sources` allows, both on, with a note per section on what changes: the address is new, or it is there already and only its secret changes, or its secret is replaced. Other addresses of the section are listed as keeping their own secret. iOS has only the Health section.
- **Plain HTTP.** On Android an `http://` address comes with a switch that allows plain HTTP, which the app refuses by default. iOS decides that differently, see [iOS](#ios).
- **Pair** appends the address to the section, or sets the secret of the address when it is already there, and then sends the test ping. **Cancel** saves nothing.

Scanning the same code again changes nothing. Scanning a code for the same address with another secret replaces only that address's secret.

## After Pair: the test ping

Right after **Pair** the app posts one test ping to the paired address, signed with the secret from the code. It is the same request as **Send test** ([transport.md](transport.md#test-ping)):

```json
{"test":true,"message":"Test ping from Life Dashboard","timestamp":"2026-11-20T12:00:00.517Z","app_version":"1.36.0","source":"health_connect","writeback":{"answer":"body"}}
```

There is one ping, also when both sections were paired. On Android its `source` is `health_connect` when the Health section was paired and `screen_time` when only Screen Time was. The iOS app sends `healthkit_ios`, with its keys sorted. The vectors [android-test-ping and ios-test-ping](../vectors/payloads.json) hold both with their signatures.

The receiver checks the signature as on every request and answers:

- **`2xx`**: the ping was delivered, and the phone says so. Android shows "Connected." with "Delivered: the receiver accepted the test ping."; in the first-run setup the same result is a short message, "Paired with health.example.com, test ping delivered". The iOS sheet says the ping was delivered.
- **`401`** for a signature that does not match, as for every request.
- Anything else, or no answer, shows that the ping failed with the reason, such as the HTTP status, and a **Try again** button. The pairing stays saved, so the user can fix the address or the network and try again later.

The test ping stores no records (R6). A receiver can use it to show the user that the phone is connected.

The app reads the body of the response to a ping only to check a signed answer ([answers.md](answers.md)). A receiver that does not implement it follows [transport.md](transport.md#test-ping) (R12); then any `2xx` stands. When the answer is signed, the app checks the signature and that the answer names this ping: a match confirms the pairing (the iOS sheet then says confirmed instead of delivered), and a mismatch fails the ping.

Delivered and confirmed are two things. Delivered means that something at the address answered `2xx`, which a server that never looked at the signature does as well. Confirmed means that the answer was signed with the secret from the code, so the receiver that made the code is the one that answered. Without the signed answer a pairing is delivered and never confirmed.

## Landing pages

The fragment is the standard. The address in front of it belongs to a sender, and each sender that reads pairing codes publishes its own:

- **An `https` landing URL.** A page that reads the fragment in the browser, shows what the code will do, and hands the fragment unchanged to the sender's app. [The landing page](#the-landing-page) below describes the one of the Life Dashboard apps. A landing page MUST read every value from the fragment, MUST NOT send the fragment or a value from it to any server, and SHOULD load nothing from another origin.
- **An app scheme**, such as `exampleapp://pair`, in front of the same fragment, for a button on a page that is already open on the phone. A custom scheme is not reserved for one app ([security.md](security.md#the-pairing-link)), so it is the second choice.

The known landing pages:

| Sender | Landing URL | App scheme | `source` of its payloads |
|---|---|---|---|
| Life Dashboard for Android and for iPhone | `https://owen282000.github.io/life-dashboard-companion-app/pair` | `lifedashboard://pair` | `health_connect`, `screen_time`, `healthkit_ios` |

A sender gets a row here through a pull request to this file, with its landing URL, its scheme when it has one, and its `source` value ([payload.md](payload.md#the-source-field)). The table is a list of what exists, not a permission: a sender that is not listed works the same way.

What a receiver does with this:

- It SHOULD offer the bare fragment as text that the user can copy, on the page that shows the QR code and behind the same fold as the address and the secret ([What a receiver shows](#what-a-receiver-shows)). A sender that the receiver has never heard of can take a pasted fragment, and the receiver needs no list of senders for it.
- It puts an `https` landing link in the QR code, the Life Dashboard one unless the user picks another. It MAY let the user pick the landing page of another sender, from the table above or from its own list.
- It MUST NOT build the link in front of a landing URL that came from a request, a query parameter or anything else the user did not choose in the receiver itself: the page at that address reads the secret.

What a sender that is not a Life Dashboard app does:

- It reads the fragment as steps 1, 3 and 4 of [How the app reads a link](#how-the-app-reads-a-link) describe: split at the first `#` by hand, split the fields before decoding them, check `v`, then `url` and `secret`, then `sources`, and refuse a `v` other than `1`.
- It accepts its own landing URL and its own scheme in front of the fragment, and SHOULD accept a fragment that is pasted without anything in front of it, starting at `v=1&`. A QR code never holds a bare fragment: a receiver puts the `https` form in it ([The link](#the-link)).
- Its scanner inside the app SHOULD also accept a code with another sender's landing URL in front, the Life Dashboard one in particular: the fragment is the same, and the receivers that exist today show only that one.
- It shows the host of `url` before it saves anything, saves nothing until the user confirms, and sends a [test ping](transport.md#test-ping) after.

The list above is for a sender that is not a Life Dashboard app. The Life Dashboard apps do not change: they read the two shapes under [The link](#the-link) and nothing else, so they take a pasted bare fragment for something that is not a pairing code.

## The landing page

[`https://owen282000.github.io/life-dashboard-companion-app/pair`](https://owen282000.github.io/life-dashboard-companion-app/pair) is the page a code points at. It is the fallback, shown when the link is opened in a browser: on a phone without the app, in a browser that does not verify App Links, and always on an iPhone. It is a static page in the Android app's repository ([docs/pair/index.html](https://github.com/owen282000/life-dashboard-companion-app/blob/1.36.0/docs/pair/index.html)), and it makes no request at all: no fetch, no fonts, no analytics, and a `no-referrer` policy.

- It reads the fragment with JavaScript, checks that `v` is `1` and that `url` has a host and `secret` is not empty, and shows "Pair Life Dashboard with <name> at <host>". Otherwise it says the link is not a pairing link.
- It hands the fragment to the app unchanged. On Android the button is an `intent://pair#<fragment>#Intent;scheme=lifedashboard;package=com.owen282000.lifedashboard;S.browser_fallback_url=...;end` link; when the app is missing, Android comes back to the page with `?missing=1` and without the secret, and the page points at the store. On an iPhone or iPad the button is `lifedashboard://pair#<fragment>`; when the page is still in front shortly after the tap, the app is missing and the page points at the App Store.
- On Android a second button, **Open in the app (other browsers)**, is a bare `lifedashboard://pair#<fragment>` link for browsers that do not handle `intent://`. Unlike the first, it is not pinned to the app's package, see [security.md](security.md#the-pairing-link).
- Once the buttons hold the fragment, it removes the fragment from the address bar and the current history entry, so the secret is not shown in the tab or brought back by a reload. What the browser recorded before that stays in its history.
- Opened without a fragment, it says what the page is for.

The page reads the secret to build its buttons. It is as trustworthy as the repository it is served from. A receiver does not host this page. It only builds links that point at it.

## iOS

The iOS app reads the same links, with these differences:

- **Health only.** iOS has no screen time to send, so the app refuses a code whose `sources` allows `screen_time` alone. [Fields](#fields) has the requirement for a code that an iPhone has to read.
- **The camera opens the landing page first.** The iOS app registers the `lifedashboard` scheme, not a universal link for `owen282000.github.io`, so the iPhone camera opens the `https` link in Safari, and the page's **Open in the app** button hands the code to the app. Scanning inside the app skips that step. A custom scheme is not reserved for one app: another app on the phone that registers `lifedashboard` could receive the code, secret included. Scanning inside the app (**Scan a pairing code**) never leaves the app and avoids that.
- **Plain HTTP to IP addresses and local names.** App Transport Security is fixed in the app, which allows plain HTTP to local networking, and iOS does not apply it to IP addresses. Instead of a switch, the sheet predicts what iOS will do: a private IP address (`10.x.x.x`, `172.16.x.x` to `172.31.x.x`, `192.168.x.x`, `100.64.x.x` to `100.127.x.x` for Tailscale, loopback, link local, IPv6 unique local and link local), a `.local` name or a name without a dot work. Plain HTTP to a public IP address is allowed by iOS, and the sheet treats it as readable by anyone on the way. Plain HTTP to a name like `ha.lan` is refused by iOS on every request, and the sheet says so before anything is saved. Use `https` and none of this applies. The list is the app's prediction of what iOS lets through, not the [private address](README.md#terms) of R26: that term has no `100.64.0.0/10` in it, so R26 still asks a receiver not to hand out a plain `http://` address in that range.
- **Home Assistant hint.** When the ping is delivered but not confirmed by a signed answer and the address looks like a Home Assistant webhook (`/api/webhook/` in the path, or `hooks.nabu.casa`), the sheet mentions that the integration's entry for this phone may have been deleted, since Home Assistant answers `200` to a webhook it no longer knows.

## What a receiver shows

A receiver that hands out codes shows these, to the user the code is for and to nobody else:

- **The QR code** of the `https` link. Error correction M and a quiet zone of four modules scan well from a laptop screen; show it at least 4 cm (about 250 CSS pixels) wide, dark on light. A link with a 64 character secret and a local address makes a code of 61 to 69 modules across (QR version 11 to 13), which phone cameras read well at that size. The integration and the Stack use error correction M.
- **Short steps**, such as the integration's: "Tap **Scan a pairing code** in the app, or point the phone's camera at the code. Check what it fills in and tap **Pair**. Tap **Sync Now**." The steps SHOULD put the in-app scanner first, for the reason under [iOS](#ios).
- **The address and the secret as text**, behind a fold, for a user who cannot scan: both can be pasted into the app's settings by hand. In the same place, the fragment as one line of text to copy, for a sender that takes a pasted code ([Landing pages](#landing-pages)).
- **Whether it worked.** Mark the phone as connected when the first validly signed request arrives, the test ping included.

And it keeps the code private:

- Anyone who sees the code can sign data as that user. Show it only after sign-in. A receiver without a sign-in shows it only to a client that connects from its own local network: the Stack serves its `/pair` page only to clients with a private address and refuses requests that came through a proxy.
- Make a code per phone, with a `url` of its own, where the receiver uses `sequence`: an address takes one install at a time (R32). A second phone that scans the first phone's code sends to the same address, and the day totals of the two replace each other with every sync ([behaviour.md](behaviour.md#two-installs-on-one-address)).
- Serve the page with `Cache-Control: no-store`, and keep the code out of emails, notifications, logs and screenshots in documentation. A screenshot or a shared screen is a copy of the secret.
- Show the code on request, not on every visit, and offer a new secret in the same place: rotating is the answer to a code that someone else saw.
- Check what the apps would refuse before showing a code: an address over 2048 characters, with whitespace, a comma, credentials or a non-ASCII host, or a secret over 512 characters or with whitespace. The Stack names the problem instead of showing a code that the phone refuses.
- An address a phone cannot reach (`localhost`, `127.0.0.1`) makes a code that pairs but whose test ping fails. A plain `http://` address with a dotted name that is not `.local` pairs on Android but not on an iPhone.

## Test vector

These inputs give exactly this link. The Android app's `PairingLinkTest`, the iOS app's tests and the integration's tests check the same string.

| Input | Value |
|---|---|
| `url` | `http://192.168.10.138:8123/api/webhook/` followed by 64 times `a` |
| `secret` | 64 times `b` |
| `name` | `Home Assistant` |
| `sources` | `health_connect`, `screen_time` |

```
https://owen282000.github.io/life-dashboard-companion-app/pair#v=1&url=http%3A%2F%2F192.168.10.138%3A8123%2Fapi%2Fwebhook%2Faaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa&secret=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb&name=Home%20Assistant&sources=health_connect%2Cscreen_time
```

The integration and the Stack leave `sources` out, which the apps read as both sections.
