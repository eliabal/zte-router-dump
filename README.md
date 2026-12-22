# zte-router-dump

**[Italiano](README.it.md)**

Copy the flash memory of **your own** ZTE router to your computer, and decrypt its `config.bin`. No soldering, no serial port, no need to open the case.

## Download

Get the file for your computer from the [latest release](../../releases/latest):

| Computer | File |
|---|---|
| Windows | `zte-router-dump-windows.exe` |
| Mac, M1 or newer | `zte-router-dump-macos-apple-silicon.zip` |
| Mac, Intel | `zte-router-dump-macos-intel.zip` |
| Linux, x64 | `zte-router-dump-linux-x64.tar.gz` |

The programs are built by GitHub from the code in this repository, but they are not signed, so your system may warn you the first time:

- **Windows:** if a blue window appears, "More info", then "Run anyway".
- **Mac:** open it once, then go to System Settings > Privacy & Security and choose "Open Anyway".

If you would rather not run a downloaded program, use the Python script: `python3 zte_router_dump.py`. It needs Python 3.8 or newer and nothing else.

## How to use it

Open the program: a menu guides you.

1. **Choose 1.** It creates `telnet_on.bin` in the `zte-router-dump` folder of your user account.
2. Open the router's web page and find the user configuration backup and restore section. **Download a normal backup first and keep it safe.** Then restore `telnet_on.bin`. Only the telnet settings change. The router restarts.
3. **Choose 2** to copy the system software, or **3** to copy everything.
    - Press Enter to accept the suggested address, user and password.
    - The computer must be connected directly to this router's network, not through a second router.
    - If your firewall asks, allow the program on **private** networks: the router sends the files to your computer. If you see `Failed to connect` or `Timeout`, the firewall is still blocking it.
4. **Choose 4** to decrypt your `config.bin`.
5. When you are done, **choose 5** and restore `telnet_off.bin`. While telnet is on, anyone on your home network can log in with the factory password.

## What you can share

| Partition | Share it? |
|---|---|
| `kernel*`, `rootfs*` | They should not contain your data, but that is not guaranteed. The software belongs to its makers. |
| everything in `PRIVATE-do-not-share` | **Never.** It holds your serial number, keys, Wi-Fi and line passwords. |

Your `config.bin` is protected only while nobody has your `tags` partition: with it, anyone can decrypt it.

## Tested routers

| Router | Firmware | Telnet | Copy | Decrypt |
|---|---|---|---|---|
| ZTE H2740 (TIM HUB+) | AGZDS_1.0.4 | yes | yes | yes |

It may work on related models such as the H388X, whose firmware contains the same telnet account and the same config format, but nobody has confirmed it yet. If you try another router, please open an issue with the model, the firmware version and what happened. **Do not attach dumps, `config.bin` or decrypted files.**

## Command line

```
zte-router-dump telnet-config on telnet_on.bin
zte-router-dump list
zte-router-dump dump [--private] [--only 2,6] [--out FOLDER] [--host 192.168.1.1]
zte-router-dump decrypt mtd2_tags.bin config.bin config.xml
```

An interrupted copy continues if you run the same command again.

## How it works

- The restore page accepts an unencrypted "type 0" config. With `<DB Attr="Inc">` only the listed tables change, so the file contains just `TelnetCfg`.
- The partitions are read from `/dev/mtdblockN` and sent to your computer with `curl`, or with `tftp` where `curl` is missing. The copy is checked against the router's own `crc32`.
- Type 4 configs use AES-256-CBC with the key `SHA256(tag 0x1004 + serial + "Mcd5c46e")`. The formula of the IV is not known, but it only affects the first 16 bytes, which are rebuilt and checked with the header CRC.

## Warnings

Use it only on a router you own or are allowed to work on. The program never writes to the router, but restoring a configuration does: you do it at your own risk. This project is not affiliated with ZTE or any provider.

MIT license.
