# Login hooks

- **`login(ctx)` runs for every chapter**, as the app makes a crawl for each. One that posts a password posts it every
  time. Where chapters do not need it, leave signing in to `check_login`, as `hooks/sites/lnmtl.com.py` does.
- **Write a `check_login(ctx)` in the same file.** The app calls it when a reader tests a login. It asks the site, returns
  nothing when the login works, and raises a `ValueError` with the reason when it does not. It must spend nothing. Do not
  name it in the spec.

## The login is a cookie

- Add a `BROWSER_LOGIN` dictionary with `url`, `cookie` and `username`, as `hooks/sites/uaa.com.py` does. The app opens a
  browser there, and gives the hook that username, with the value of the cookie as the password.
- `hooks/lib/cookie_login.py` writes the dictionaries, checks what the reader gave, and sends the cookie with every page.
  For WordPress use `hooks/lib/wordpress_login.py` as well. `hooks/sites/eternalune.com.py` uses both.

## The login is a token in local storage

Give `storage` (how its key starts) and `field` (its name in the JSON kept there) in place of `cookie`, as
`hooks/sites/wuxiaworld.com.py` does. The `url` must be on the subdomain that keeps it.

## The username or the password is something else

Say so in a `LOGIN_FORM` dictionary beside the hook. `hooks/sites/wuxiaworld.com.py` has one.

| Key         | Says                                                                                     |
| ----------- | ---------------------------------------------------------------------------------------- |
| `password`  | what it is                                                                               |
| `help`      | where to find it                                                                         |
| `note`      | what to know before using it, such as what it spends                                     |
| `usernames` | the only ones the hook takes, each with a few words. A reader can keep a login for each  |
