# PortWatch

Porte, connessioni e firewall del tuo computer in un'unica pagina del browser. Per Windows 10 e 11,
64 bit. Non serve installare Python.

## Avvio

1. Copia `portwatch.exe` in una cartella a tua scelta.
2. Aprilo con un doppio clic: dopo qualche secondo la pagina si apre nel browser.

L'eseguibile non è firmato, quindi Windows può mostrare l'avviso "PC protetto da Windows". Se il
file viene da una fonte di cui ti fidi, scegli **Ulteriori informazioni** e poi **Esegui comunque**.
Anche qualche antivirus potrebbe segnalarlo per errore.

Per aggiornare usa l'ingranaggio, poi **Aggiornamenti**: PortWatch scarica la nuova versione e si
riavvia, mantenendo impostazioni e privilegi. Per disinstallare, spegnilo ed elimina il
file e la cartella `.portwatch` nella tua cartella utente.

## Spegnere e riaprire

PortWatch lavora senza finestre: se chiudi la scheda del browser resta acceso. Per spegnerlo premi
il **pulsante rosso** in alto a destra nella pagina.

Se hai chiuso la scheda, avvia di nuovo PortWatch: riapre la pagina di quello già acceso. Fa
eccezione, su Windows, PortWatch avviato come amministratore, che per sicurezza non si può riaprire:
spegnilo prima di chiudere la scheda.

## Aprire come amministratore

Senza diritti di amministratore PortWatch funziona, ma alcuni processi possono mancare. Per aprirlo
sempre come amministratore premi l'ingranaggio, scegli **Avvio → Amministratore**, poi spegni
PortWatch e riaprilo: a ogni avvio il sistema chiederà conferma o la password. Se rifiuti, si apre
come utente standard.

Su Windows, da amministratore non si possono riavviare i servizi. Se confermi con le credenziali di
un altro account, vedrai i progetti di quell'account.

## Opzioni

Da terminale, con `.\portwatch.exe`:

| Opzione | Effetto |
|---|---|
| `--port 9000` | avvia un PortWatch separato su un'altra porta (predefinita: 7878; se è occupata, prova le successive); si riapre solo dal suo indirizzo |
| `--no-open` | non apre il browser |
| `--admin` | apre come amministratore, solo per questa volta |
| `--no-admin` | apre con i permessi attuali, ignorando l'impostazione salvata |
| `--json` | stampa lo stato in formato JSON ed esce |
| `--version` | mostra la versione |

## Da sapere

- La pagina è raggiungibile solo da questo computer e PortWatch non invia dati all'esterno;
  contatta GitHub solo quando cerchi o installi un aggiornamento.
- Se compare "Accesso negato", avvia di nuovo PortWatch: l'indirizzo cambia a ogni accensione.
- In alto nella pagina vedi il tuo utente e i suoi permessi.
- L'output dei servizi riavviati da PortWatch è in `.portwatch\logs`, nella tua cartella utente.

## Linux (in prova)

La versione per Linux (`portwatch-linux-x86_64.tar.gz`, 64 bit) è stata verificata su Ubuntu 22.04 e
26.04. Per installarla:

```bash
tar -xzf portwatch-linux-x86_64.tar.gz
cd portwatch-linux-x86_64
./install.sh
```

L'installazione riguarda solo il tuo utente, non richiede `sudo` e aggiunge PortWatch al menu delle
applicazioni. Si aggiorna come su Windows, dall'ingranaggio; per usarlo senza
installare, `./portwatch`.

Per disinstallare, fai clic destro sull'icona di PortWatch e scegli **Disinstalla**, oppure da
terminale `~/.local/bin/portwatch --uninstall`. Impostazioni e log restano in `~/.portwatch`.

## Licenza

PortWatch è distribuito con licenza MIT (file `LICENSE`). Le licenze dei componenti inclusi sono nel
file `THIRD_PARTY_LICENSES`.
