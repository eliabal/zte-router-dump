# zte-router-dump

**[English](README.md)**

Un piccolo programma che copia sul computer la memoria del tuo modem ZTE e trasforma il backup della sua configurazione in un file leggibile, senza aprire il modem.

1. **Scaricalo** dall'[ultima versione](https://github.com/eliabal/zte-router-dump/releases/latest) e aprilo: [Windows](https://github.com/eliabal/zte-router-dump/releases/latest/download/zte-router-dump-windows.exe) · [Mac M1 o più recente](https://github.com/eliabal/zte-router-dump/releases/latest/download/zte-router-dump-macos-apple-silicon.zip) · [Mac Intel](https://github.com/eliabal/zte-router-dump/releases/latest/download/zte-router-dump-macos-intel.zip) · [Linux](https://github.com/eliabal/zte-router-dump/releases/latest/download/zte-router-dump-linux-x64.tar.gz)
2. **Premi `1` e poi Invio.** Crea il file `telnet_on.bin`.
3. **Nella pagina del modem**, `http://192.168.1.1`, vai in *Gestione & Diagnosi > Gestione del sistema > Gestione configurazione utente*. Prima salva un backup (*Backup configurazione*), poi ripristina `telnet_on.bin` (*Ripristino configurazione*) e aspetta che il modem si riavvii.
4. **Torna al programma, premi il numero che ti serve e poi Invio.** A ogni domanda premi ancora Invio, senza scrivere nulla.
    - `2` copia il software di sistema
    - `3` copia tutto, password comprese
    - `4` trasforma il backup in un file leggibile, `config.xml`, con le tue impostazioni e password: quando te lo chiede, trascina nella finestra il `config.bin` che hai salvato
5. **Quando hai finito, premi `5`** e ripristina `telnet_off.bin` allo stesso modo, per chiudere l'accesso che avevi aperto.

**Non condividere mai la cartella `PRIVATE-do-not-share` né il tuo `config.bin`:** contengono le tue password.

## Hai un altro router? Provalo!

Finora il funzionamento è confermato solo sul router in questa tabella, ma potrebbe funzionare anche su altri:

| Router | Firmware | Telnet | Copia | Decifratura |
|---|---|---|---|---|
| ZTE H2740 (TIM HUB+) | AGZDS_1.0.4 | sì | sì | sì |

L'H388X è un buon candidato: il suo firmware contiene lo stesso account telnet e lo stesso formato di configurazione. Prima di tutto salva il backup del passo 3, così puoi tornare indietro.

Se ti fa piacere contribuire, **[facci sapere qui se funziona o no](https://github.com/eliabal/zte-router-dump/issues/new?title=Router%20test%3A%20MODEL)**: scrivi il modello del router, la versione del firmware e quali passaggi sono riusciti. Anche un "no" è utile. Aggiungeremo il tuo router alla tabella. **Non allegare copie della memoria, `config.bin` o file decifrati.**

Vuoi migliorare il codice? Le pull request sono benvenute. Tutto il programma è in `zte_router_dump.py`, e `python3 -m unittest discover tests` lo prova con un router simulato.

## Se qualcosa non va

| Cosa vedi | Cosa fare |
|---|---|
| Windows mostra una finestra blu | Fai clic su "Ulteriori informazioni" e poi su "Esegui comunque". Il programma non è firmato con un certificato a pagamento. |
| Il Mac blocca il programma | Apri Impostazioni di Sistema > Privacy e sicurezza e fai clic su "Apri comunque". |
| Il computer chiede il permesso per la rete | Consenti il programma sulle **reti private**: è il modem a inviare i file al computer. |
| `Failed to connect` o `Timeout` | Il firewall blocca ancora il programma. Consentilo e riprova. |
| `cannot open telnet` | Il modem si sta ancora riavviando, oppure il passo 3 non è riuscito. Aspetta due minuti, poi ripetilo. |
| `telnet login refused` | Il tuo modem usa un'altra password. Non insistere: si blocca per un po'. |
| La pagina del modem è scaduta | Ricaricala, accedi di nuovo e riprova. |
| Il modem non funziona più come prima | Ripristina il backup salvato al passo 3. |

## Esecuzione

I programmi sono compilati da GitHub Actions a partire dal codice di questo repository. Se preferisci non usare un programma scaricato, c'è lo script Python: `python3 zte_router_dump.py`. Serve solo Python 3.8 o successivo. Senza argomenti mostra lo stesso menu.

È il modem a inviare i file al computer. Il computer deve quindi essere collegato direttamente alla rete di questo modem, non attraverso un secondo router, e il suo firewall deve accettare le connessioni in entrata verso il programma.

`telnet_off.bin` ha lo stesso formato di `telnet_on.bin`, ma non è ancora stato provato su un modem vero.

## Cosa puoi condividere

| Partizione | Si può condividere? |
|---|---|
| `kernel*`, `rootfs*` | Non dovrebbero contenere dati tuoi, ma non è garantito. Il software appartiene ai suoi produttori. |
| tutto ciò che è in `PRIVATE-do-not-share` | **Mai.** Contiene seriale, chiavi, password del Wi-Fi e della linea. |

Il tuo `config.bin` è protetto solo finché nessuno ha la tua partizione `tags`: con quella, chiunque può decifrarlo.

## Avvertenze

Usalo solo su un modem tuo o su cui hai il permesso di lavorare. Il programma non scrive mai sul modem, ma il ripristino di una configurazione sì: lo fai a tuo rischio. Il progetto non è collegato a ZTE o ad alcun operatore.

I dettagli tecnici e i comandi sono nel [README in inglese](README.md). Licenza MIT.
