"""Lays out the Microsoft Store package: the app's folder, its icons and a manifest. makeappx then packs it.

  python store/make_msix.py --app desktop/dist/App --out msix --version 1.0.12.0

store/app.json says what the app is. store/identity.json holds the three values Partner Center gives out when the
app's name is reserved (Product identity page). They aren't secret.
"""
import argparse
import json
import shutil
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

HERE = Path(__file__).resolve().parent


def manifest(app: dict, ident: dict, version: str) -> str:
    q = lambda s: quoteattr(str(s))
    files = ""
    if app.get("fileTypes"):
        types = "".join(f"<uap:FileType>{escape(t)}</uap:FileType>" for t in app["fileTypes"])
        files = f"""
      <Extensions>
        <uap:Extension Category="windows.fileTypeAssociation">
          <uap:FileTypeAssociation Name={q(app["fileTypeName"])}>
            <uap:DisplayName>{escape(app["fileTypeDisplay"])}</uap:DisplayName>
            <uap:SupportedFileTypes>{types}</uap:SupportedFileTypes>
          </uap:FileTypeAssociation>
        </uap:Extension>
      </Extensions>"""
    return f"""<?xml version="1.0" encoding="utf-8"?>
<Package xmlns="http://schemas.microsoft.com/appx/manifest/foundation/windows10"
  xmlns:uap="http://schemas.microsoft.com/appx/manifest/uap/windows10"
  xmlns:rescap="http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities"
  IgnorableNamespaces="uap rescap">
  <Identity Name={q(ident["name"])} Publisher={q(ident["publisher"])} Version={q(version)} ProcessorArchitecture="x64" />
  <Properties>
    <DisplayName>{escape(ident["displayName"])}</DisplayName>
    <PublisherDisplayName>{escape(ident["publisherDisplayName"])}</PublisherDisplayName>
    <Logo>Assets\\StoreLogo.png</Logo>
  </Properties>
  <Dependencies>
    <TargetDeviceFamily Name="Windows.Desktop" MinVersion="10.0.19041.0" MaxVersionTested="10.0.26100.0" />
  </Dependencies>
  <Resources><Resource Language="en-us" /></Resources>
  <Applications>
    <Application Id="App" Executable={q(app["exe"])} EntryPoint="Windows.FullTrustApplication">
      <uap:VisualElements DisplayName={q(ident["displayName"])} Description={q(app["description"])} BackgroundColor="transparent"
        Square150x150Logo="Assets\\Square150x150Logo.png" Square44x44Logo="Assets\\Square44x44Logo.png">
        <uap:DefaultTile Wide310x150Logo="Assets\\Wide310x150Logo.png" />
      </uap:VisualElements>{files}
    </Application>
  </Applications>
  <Capabilities>
    <rescap:Capability Name="runFullTrust" />
  </Capabilities>
</Package>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--app", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--version", required=True)
    a = ap.parse_args()
    if not a.version.endswith(".0") or a.version.startswith("0"):
        ap.error("the Store wants a version like 1.0.12.0")
    app = json.loads((HERE / "app.json").read_text(encoding="utf-8"))
    ident = json.loads((HERE / "identity.json").read_text(encoding="utf-8"))
    if not (a.app / app["exe"]).is_file():
        ap.error(f"{a.app / app['exe']} isn't there")
    shutil.rmtree(a.out, ignore_errors=True)
    shutil.copytree(a.app, a.out)
    shutil.copytree(HERE / "assets", a.out / "Assets")
    (a.out / "AppxManifest.xml").write_text(manifest(app, ident, a.version), encoding="utf-8")
    print(f"{ident['displayName']} {a.version}, identity {ident['name']}")


if __name__ == "__main__":
    main()
