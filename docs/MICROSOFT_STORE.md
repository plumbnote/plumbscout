# Publishing PlumbScout in the Microsoft Store

The Microsoft Store signs MSIX packages for free, so Windows users get a signed app without a
paid code-signing certificate. Every release build makes an unsigned `.msix` for this.

1. **Reserve the name.** Create a free individual account in
   [Partner Center](https://partner.microsoft.com/dashboard), then reserve the app name
   "PlumbScout" (Apps and games, New product, MSIX or PWA app).
2. **Copy the identity.** In the product's Product identity page, note
   `Package/Identity/Name`, `Package/Identity/Publisher` and `Package/Properties/PublisherDisplayName`.
3. **Set three repository variables** (Settings, Secrets and variables, Actions, Variables):
   `MSIX_IDENTITY_NAME`, `MSIX_PUBLISHER`, `MSIX_PUBLISHER_DISPLAY_NAME`, with those values.
   Without them the package uses placeholders (`Plumbnote.PlumbScout`, `CN=Plumbnote`,
   `Plumbnote`) that the Store will not accept.
4. **Download the package.** Open the "Release" workflow run for the version tag and download
   the `plumbscout-msix` artifact. It is not a release asset: an unsigned MSIX cannot be installed.
5. **Submit.** Create a submission in Partner Center and upload the `.msix` under Packages.
   The Store certifies and signs it.

The package is built by `packaging/msix/build_msix.py` from `packaging/msix/AppxManifest.xml`
(full-trust desktop app, version `<app version>.0`, logos made from `assets/logo.png`).
