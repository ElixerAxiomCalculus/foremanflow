# Security

## Report a weakness

Please do not open an issue. Use **Security, Report a vulnerability** in this repository. Only the maintainer sees it there. Describe what an attacker can do and how to repeat it. Do not send real keys or company data.

One person maintains ForemanFlow. You will get an answer as soon as possible, and credit in the changelog if you want it.

## Supported versions

Only the newest version gets corrections. The app offers it by itself.

## How the app protects you

- The service listens on this computer only, on a free port, with a new random token at each start. It accepts only the window of the app.
- The page has no access to files, programs or the shell. It can open a fixed list of web addresses, in your own browser.
- Scripts and fonts come only from the installer. Packages and models are pinned, and each file is checked against its SHA-256 value.
- Updates are signed. The app refuses an update whose signature does not fit.
- Files that you add are untrusted: size, type, pages and time are limited, and they are read in another process.
- When the app ends, Windows ends all its helper programs.

## What it does not protect

Your data lies unencrypted in your Windows account. Anyone who can use your account can read it. Switch on BitLocker or device encryption if others can reach the computer.
