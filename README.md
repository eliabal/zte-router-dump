# zte-router-dump

**[Italiano](README.it.md)**

A small program that copies the memory of your own ZTE router to your computer and turns its configuration backup into a file you can read, without opening the router.

1. **Download it** from the [latest release](https://github.com/eliabal/zte-router-dump/releases/latest) and open it: [Windows](https://github.com/eliabal/zte-router-dump/releases/latest/download/zte-router-dump-windows.exe) · [Mac M1 or newer](https://github.com/eliabal/zte-router-dump/releases/latest/download/zte-router-dump-macos-apple-silicon.zip) · [Mac Intel](https://github.com/eliabal/zte-router-dump/releases/latest/download/zte-router-dump-macos-intel.zip) · [Linux](https://github.com/eliabal/zte-router-dump/releases/latest/download/zte-router-dump-linux-x64.tar.gz)
2. **Press `1`, then Enter.** It creates the file `telnet_on.bin`.
3. **On the router's page**, `http://192.168.1.1`, go to *Gestione & Diagnosi > Gestione del sistema > Gestione configurazione utente*. First save a backup (*Backup configurazione*), then restore `telnet_on.bin` (*Ripristino configurazione*) and wait for the router to restart.
4. **Back in the program, press the number you need, then Enter.** Press Enter again at every question, without typing anything.
    - `2` copies the system software
    - `3` copies everything, passwords included
    - `4` turns the backup into a readable file, `config.xml`, with your settings and passwords: when asked, drag the `config.bin` you saved into the window
5. **When you have finished, press `5`** and restore `telnet_off.bin` in the same way, to close the access you opened.

**Never share the folder `PRIVATE-do-not-share` or your `config.bin`:** they contain your passwords.

## Do you have another router? Try it!

So far it is confirmed only on the router in this table, but it may work on others:

| Router | Firmware | Telnet | Copy | Decrypt |
|---|---|---|---|---|
| ZTE H2740 (TIM HUB+) | AGZDS_1.0.4 | yes | yes | yes |

The H388X is a good candidate: its firmware contains the same telnet account and the same config format. Save the backup in step 3 before anything else, so you can go back.

If you would like to help, **[tell us here whether it works or not](https://github.com/eliabal/zte-router-dump/issues/new?title=Router%20test%3A%20MODEL)**: write the router model, the firmware version and which steps worked. A "no" is useful too. We will add your router to the table. **Do not attach memory copies, `config.bin` or decrypted files.**

Would you like to improve the code? Pull requests are welcome. The whole program is in `zte_router_dump.py`, and `python3 -m unittest discover tests` tests it against a simulated router.

## If something goes wrong

| What you see | What to do |
|---|---|
| Windows shows a blue window | Click "More info", then "Run anyway". The program is not signed with a paid certificate. |
| The Mac blocks the program | Open System Settings > Privacy & Security and click "Open Anyway". |
| The computer asks about the network | Allow the program on **private networks**: the router sends the files to your computer. |
| `Failed to connect` or `Timeout` | The firewall is still blocking the program. Allow it and try again. |
| `cannot open telnet` | The router is still restarting, or step 3 did not work. Wait two minutes, then repeat it. |
| `telnet login refused` | Your router uses another password. Do not keep trying: it locks itself for a while. |
| The router's page has expired | Reload it, log in and try again. |
| The router no longer works as before | Restore the backup you saved in step 3. |

## Running it

The programs are built by GitHub Actions from the code in this repository. If you would rather not run a downloaded program, use the Python script: `python3 zte_router_dump.py`. It needs Python 3.8 or newer and nothing else. With no arguments it shows the same menu.

The router sends the files to your computer, so the computer must be connected directly to this router's network, not through a second router, and its firewall must allow incoming connections to the program.

`telnet_off.bin` has the same format as `telnet_on.bin`, but it has not been tested on a real router yet.

## What you can share

| Partition | Share it? |
|---|---|
| `kernel*`, `rootfs*` | They should not contain your data, but that is not guaranteed. The software belongs to its makers. |
| everything in `PRIVATE-do-not-share` | **Never.** It holds your serial number, keys, Wi-Fi and line passwords. |

Your `config.bin` is protected only while nobody has your `tags` partition: with it, anyone can decrypt it.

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
