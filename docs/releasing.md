# Releasing

For the maintainer. ForemanFlow is developed in a private working repository. This public repository gets a copy of what users and contributors need. Its history starts with the first release.

## The updater key

Every update is signed. The app accepts only updates that fit its public key in `frontend-software/src-tauri/tauri.conf.json`.

- The private key is never in a repository, a log or a chat. Keep **two offline copies**, for example on two USB sticks in two places.
- **If it is lost, existing users can never be updated again.** They would have to install a new app by hand.
- If someone else gets it, they could publish harmful updates. Keep it like the key of a house.
- GitHub needs it to build a release: **Settings, Secrets and variables, Actions, New repository secret**, name `TAURI_SIGNING_PRIVATE_KEY`, value: the whole content of the key file. If the key has a password, add it as `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`.

## Update the packages

Do this in the working repository before each release. Dependabot proposes no regular updates for npm, cargo and uv, because a changed lock file also needs new licence notices, and the check *Windows shell and licences* fails without them. It still updates the GitHub Actions once a month, and its security alerts stay on. If it opens a pull request for a security problem, make the same update here by hand and close it.

1. Look at the security alerts of this repository: **Security, Dependabot alerts**. They come first.
2. Update within the allowed versions:

   ```powershell
   npm update
   cd frontend-software/src-tauri ; cargo update ; cd ../..
   cd backend ; uv lock --upgrade ; uv sync --frozen ; cd ..
   ```

   A new `uv.lock` makes every user fetch packages again. Leave it as it is when nothing in it needs an update.
3. Take a new major version on its own, one package at a time, and read its notes first.
4. Run `node scripts/notices.mjs`. It writes `THIRD_PARTY_NOTICES.md` and `THIRD_PARTY_LICENSES.txt` again and stops at an unknown licence. Never loosen this check.
5. Run all tests, see [Building](building.md). `scripts/synthetic_figures.py` must say *Identical*. If a figure moves, find the package that moves it and keep its old version.
6. Commit the lock files together with the two notice files. Then make the release.

## Make a release

In the working repository:

1. Set the version once: `node scripts/version.mjs 1.0.1`
2. Write the entry in `CHANGELOG.md` with its date (`## 1.0.1 - 2027-01-15`), then run `node scripts/releases.mjs`.
3. Check the notices: `node scripts/notices.mjs --check`.
4. Publish the code: `scripts/publish-foremanflow.ps1`. It copies an allow list, builds, tests, scans for secrets and shows the difference before it pushes.

In this repository:

5. When all checks are green, set the tag: `git tag v1.0.1`, then `git push origin v1.0.1`.
6. The workflow *Release* tests, builds, tries the installer on a clean Windows machine and makes a **draft**. As long as nothing is published, you can delete the tag, set it on a newer commit and push it: the new draft replaces the old one. A published version is never replaced; it needs a new version number.
7. Install the draft on a second computer. Then press **Publish**. From this moment on the apps offer the update.

After publishing, `node scripts/installer.mjs <installer> <version>` in the working repository puts size and SHA-256 on the website.

## What a release holds

| File | Purpose |
| --- | --- |
| `ForemanFlow-Setup.exe` | The installer. Its name never changes, because the website links to it |
| `latest.json` | What the updater reads: version, signature, size and news |
| `SHA256SUMS.txt` | Checksums of the files |
| `components.json` | Every component with version and licence, in the CycloneDX form |

## Beta versions

A tag with a suffix, such as `v1.1.0-beta.1`, makes a draft marked as a pre-release. Normal users never get it. The workflow *Channels* copies `latest.json` of every published version to a release named `beta`, which only the apps with **Take part in the beta** read.

## A bad release

The app goes back to the version before when a new one does not start. For everything else, publish a higher version with the correction. Do not replace files of a published release: their checksums are known.

## Signing for Windows

The installer is not signed with a certificate for Windows yet. The step in the workflow *Release* is ready and is skipped while the variable `SIGNPATH_ORGANIZATION` is empty. When a certificate exists, set the variables `SIGNPATH_ORGANIZATION`, `SIGNPATH_PROJECT` and `SIGNPATH_POLICY` and the secret `SIGNPATH_API_TOKEN`. The updater signature is made after this step, because it covers the final file.

## Bring in a contribution

1. Review and merge the pull request here, once its checks are green.
2. In the working repository: `scripts/import-contribution.ps1 -Commit <commit>`. It takes the change as a patch, puts it into the same places and keeps the name of the author.
3. Test it there and commit. The next publication then holds the same change, so nothing is lost.

Do this before the next publication. The publish script stops when this repository holds a change that the working repository does not know.
