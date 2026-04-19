from __future__ import annotations

import sys
import traceback
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: py -3.11 diag_tdata.py <path_to_tdata>")
        return 2

    tdata_path = Path(sys.argv[1]).resolve()
    print(f"tdata: {tdata_path}")
    print(f"exists: {tdata_path.exists()}  is_dir: {tdata_path.is_dir()}")
    if tdata_path.is_dir():
        print("contents:")
        for p in sorted(tdata_path.iterdir()):
            size = p.stat().st_size if p.is_file() else "<dir>"
            print(f"  {p.name:40} {size}")

    import opentele.td.tdesktop as tdesk_mod
    from opentele.td.tdesktop import TDesktop
    from opentele.td import shared as td
    from opentele.td.configs import QByteArray, QDataStream, Expects, QDataStreamFailed
    from opentele.td.storage import Storage
    from opentele.td.auth import AuthKey
    from opentele.td.account import Account as TdAccount

    def verbose_loadFromTData(self):
        print("\n--- __loadFromTData verbose ---")
        print(f"basePath: {self.basePath}  keyFile: {self.keyFile}")
        keyData = Storage.ReadFile("key_" + self.keyFile, self.basePath)
        print(f"keyData version: {keyData.version}")

        salt, keyEncrypted, infoEncrypted = QByteArray(), QByteArray(), QByteArray()
        keyData.stream >> salt >> keyEncrypted >> infoEncrypted
        print(f"stream status: {keyData.stream.status()}")
        print(f"salt len: {len(salt)}  keyEnc len: {len(keyEncrypted)}  infoEnc len: {len(infoEncrypted)}")

        self._TDesktop__AppVersion = keyData.version
        self._TDesktop__passcodeKey = Storage.CreateLocalKey(salt, QByteArray(self._TDesktop__passcodeBytes))
        try:
            keyInnerData = Storage.DecryptLocal(keyEncrypted, self.passcodeKey)
        except BaseException as e:
            print(f"DecryptLocal(keyEncrypted) FAILED: {type(e).__name__}: {e}")
            traceback.print_exc()
            raise

        self._TDesktop__localKey = AuthKey(keyInnerData.stream.readRawData(256))
        self._TDesktop__passcodeKeyEncrypted = keyEncrypted
        self._TDesktop__passcodeKeySalt = salt

        try:
            info = Storage.DecryptLocal(infoEncrypted, self.localKey)
        except BaseException as e:
            print(f"DecryptLocal(infoEncrypted) FAILED: {type(e).__name__}: {e}")
            traceback.print_exc()
            raise

        count = info.stream.readInt32()
        print(f"accounts count in key_datas: {count}")

        for i in range(count):
            idx = info.stream.readInt32()
            print(f"\n  account slot {i}: index={idx}")
            if not (0 <= idx < TDesktop.kMaxAccounts):
                print("    index out of range, skipping")
                continue
            try:
                a = TdAccount(self, basePath=self.basePath, api=self.api,
                              keyFile=self.keyFile, index=idx)
                storage = a._Account__localKey  # noqa — неважно
                local = a._local  # StorageAccount
                print(f"    basePath(account): {local.basePath}")
                try:
                    local.mapData.read(self._TDesktop__localKey, QByteArray())
                    print("    mapData.read OK")
                except BaseException as me:
                    print(f"    mapData.read FAILED: {type(me).__name__}: {me}")
                    traceback.print_exc()
                try:
                    local._StorageAccount__localKey = self._TDesktop__localKey
                    local.readMtpData()
                    print("    readMtpData OK")
                except BaseException as me:
                    print(f"    readMtpData FAILED: {type(me).__name__}: {me}")
                    traceback.print_exc()

                a.prepareToStart(self._TDesktop__localKey)
                print(f"    isLoaded: {a.isLoaded()}")
                if a.isLoaded():
                    self.accounts.append(a)
            except BaseException as e:
                print(f"    FAILED prepareToStart: {type(e).__name__}: {e}")
                traceback.print_exc()

        print(f"\nloaded accounts: {len(self.accounts)}")
        Expects(len(self.accounts) > 0, "No account has been loaded")
        self._TDesktop__active_index = 0

    tdesk_mod.TDesktop._TDesktop__loadFromTData = verbose_loadFromTData

    try:
        t = TDesktop(str(tdata_path))
        print(f"\nisLoaded: {t.isLoaded()}  accounts: {len(t.accounts)}")
    except BaseException as e:
        print(f"\n!!! failed: {type(e).__name__}: {e}")
        traceback.print_exc()

    return 0


if __name__ == "__main__":
    sys.exit(main())
