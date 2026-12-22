# Facebook and Instagram Reels posting

After the YouTube upload succeeds, `run-daily` posts the same Short as a Reel to your Facebook Page and Instagram account. Each platform is skipped if its ids are missing. A Meta failure never fails the day or re-posts to YouTube; it is written to the item's `notes` and the publish log.

## One-time setup (owner)
1. Create a **Facebook Page** and an Instagram **Professional** (Creator or Business) account; link the Instagram account to the Page (Page settings > Linked accounts).
2. Create an app at developers.facebook.com (type Business). Add the **Facebook Login for Business / Instagram API** products.
3. In Graph API Explorer, generate a user token with `pages_show_list, pages_read_engagement, pages_manage_posts, instagram_basic, instagram_content_publish, business_management`, exchange it for a long-lived token, then call `GET /me/accounts` to get the **Page access token** (a Page token from a long-lived user token does not expire) and the Page id.
4. `GET /<page-id>?fields=instagram_business_account` gives the Instagram user id.
5. Add GitHub Actions **secrets**: `META_PAGE_ID`, `META_PAGE_TOKEN`, `IG_USER_ID`.
6. Run **Actions > Daily publish** manually first. Until your app passes Meta App Review (or while it is in development mode with you as admin), posts only work for accounts with a role on the app; that is fine for your own Page.

`python -m autopilot doctor` shows which platforms are configured. Optional variable `META_API_VERSION` (default `v21.0`).

## Not yet tested against the live API
The code follows Meta's documented Reels flows (Facebook `video_reels` start/upload/finish, Instagram resumable container, status poll, `media_publish`) and is covered by tests with a faked Graph API, but it has not run against a real account. Run it once with a test Page first and check Meta's current docs if a call is rejected.
