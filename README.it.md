# zte-router-dump

**[English](README.md)**

Copia sul computer la memoria del **tuo** modem ZTE e decifra il suo `config.bin`. Senza saldature, senza porta seriale e senza aprire il modem.

## Scarica

Prendi il file adatto al tuo computer dall'[ultima versione](../../releases/latest):

| Computer | File |
|---|---|
| Windows | `zte-router-dump-windows.exe` |
| Mac M1 o più recente | `zte-router-dump-macos-apple-silicon.zip` |
| Mac Intel | `zte-router-dump-macos-intel.zip` |
| Linux x64 | `zte-router-dump-linux-x64.tar.gz` |

I programmi sono compilati da GitHub a partire dal codice di questa pagina, ma non sono firmati. La prima volta il sistema potrebbe quindi mostrare un avviso:

- **Windows:** se compare una finestra blu, "Ulteriori informazioni", poi "Esegui comunque".
- **Mac:** aprilo una volta, poi vai in Impostazioni di Sistema > Privacy e sicurezza e scegli "Apri comunque".

Se preferisci non usare un programma scaricato, c'è lo script Python: `python3 zte_router_dump.py`. Serve solo Python 3.8 o successivo.

## Come si usa

Apri il programma: ti guida un menu in inglese.

1. **Scegli 1.** Crea `telnet_on.bin` nella cartella `zte-router-dump` del tuo utente.
2. Apri la pagina web del modem e cerca la sezione di backup e ripristino della configurazione utente. **Prima scarica un backup normale e conservalo.** Poi ripristina `telnet_on.bin`. Cambiano solo le impostazioni di telnet. Il modem si riavvia.
3. **Scegli 2** per copiare il software di sistema, oppure **3** per copiare tutto.
    - Premi Invio per accettare indirizzo, utente e password proposti.
    - Il computer deve essere collegato direttamente alla rete di questo modem, non attraverso un secondo router.
    - Se il firewall lo chiede, consenti il programma sulle reti **private**: è il modem a inviare i file al computer. Se leggi `Failed to connect` o `Timeout`, il firewall lo sta ancora bloccando.
4. **Scegli 4** per decifrare il tuo `config.bin`.
5. Quando hai finito, **scegli 5** e ripristina `telnet_off.bin`. Finché telnet è acceso, chiunque sia nella tua rete di casa può entrare con la password di fabbrica.

## Cosa puoi condividere

| Partizione | Si può condividere? |
|---|---|
| `kernel*`, `rootfs*` | Non dovrebbero contenere dati tuoi, ma non è garantito. Il software appartiene ai suoi produttori. |
| tutto ciò che è in `PRIVATE-do-not-share` | **Mai.** Contiene seriale, chiavi, password del Wi-Fi e della linea. |

Il tuo `config.bin` è protetto solo finché nessuno ha la tua partizione `tags`: con quella, chiunque può decifrarlo.

## Modem provati

| Modem | Firmware | Telnet | Copia | Decifratura |
|---|---|---|---|---|
| ZTE H2740 (TIM HUB+) | AGZDS_1.0.4 | sì | sì | sì |

Potrebbe funzionare su modelli simili come l'H388X, il cui firmware contiene lo stesso account telnet e lo stesso formato di configurazione, ma nessuno l'ha ancora confermato. Se provi un altro modem, apri una issue con modello, versione del firmware e risultato. **Non allegare copie della memoria, `config.bin` o file decifrati.**

## Avvertenze

Usalo solo su un modem tuo o su cui hai il permesso di lavorare. Il programma non scrive mai sul modem, ma il ripristino di una configurazione sì: lo fai a tuo rischio. Il progetto non è collegato a ZTE o ad alcun operatore.

I dettagli tecnici e i comandi sono nel [README in inglese](README.md). Licenza MIT.
