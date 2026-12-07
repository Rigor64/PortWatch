<p align="center">
  <img src="src/portwatch/web/door.png" alt="Icona di PortWatch" width="96">
</p>

<h1 align="center">PortWatch</h1>

<p align="center">
  Porte, connessioni e firewall del tuo computer in un'unica pagina.
</p>

PortWatch ti mostra quali programmi tengono aperte le porte del computer, a partire da quelli avviati
da VS Code e rimasti attivi in background: server dimenticati, terminali chiusi a metà, servizi che
occupano una porta che ti serve. Si apre nel browser e da lì puoi metterli in pausa, riavviarli o
chiuderli.

> [!NOTE]
> PortWatch è pensato per Windows 10 e 11, 64 bit. La versione Linux è **in prova**, verificata su
> Ubuntu 22.04 e 26.04.

## Funzionalità

- **Progetti:** i tuoi servizi TCP in ascolto, raggruppati per cartella di progetto, con
  l'indicazione di quelli avviati da VS Code e derivati (VSCodium, Cursor, Windsurf). Puoi **mettere
  in pausa, riprendere, riavviare o chiudere** un servizio insieme a tutti i processi che ha avviato.
- **Applicazioni e sistema:** i servizi dei programmi installati e dell'editor, separati dai
  progetti.
- **Porte:** porte TCP e UDP aperte, con il processo che le usa e chi può raggiungerle (solo questo
  computer, una interfaccia o tutta la rete).
- **Connessioni:** connessioni attive, divise tra questo computer, rete locale e internet.
- **Firewall** (sola lettura): profili e regole attive di Windows Firewall, firewall di terze parti
  registrati.
- **Interfacce** (sola lettura): interfacce fisiche, virtuali e VPN.

La ricerca agisce su tutte le tab. Dall'ingranaggio si scelgono il tema (chiaro, scuro o automatico)
e l'avvio come amministratore, si installano gli aggiornamenti e si vedono i dati del computer. In
alto sono sempre indicati l'utente e i suoi permessi.

## Installazione

Scarica PortWatch dalla [pagina dell'ultima versione](https://github.com/Rigor64/PortWatch/releases/latest).
Non serve installare altro.

### Windows

1. Scarica `portwatch.exe` e mettilo in una cartella a tua scelta.
2. Aprilo con un doppio clic: dopo qualche secondo la pagina si apre nel browser.

Il programma non è firmato, quindi Windows può mostrare l'avviso "PC protetto da Windows". Se lo hai
scaricato dalla pagina qui sopra, scegli **Ulteriori informazioni** e poi **Esegui comunque**. Anche
qualche antivirus potrebbe segnalarlo per errore.

### Linux (in prova)

Scarica `portwatch-linux-x86_64.tar.gz`, apri il terminale nella cartella del download ed esegui:

```bash
tar -xzf portwatch-linux-x86_64.tar.gz
cd portwatch-linux-x86_64
./install.sh
```

Non serve `sudo`: PortWatch viene installato solo per il tuo utente e compare nel menu delle
applicazioni.

## Spegnere e riaprire

Se chiudi la scheda del browser, PortWatch resta acceso. Per spegnerlo premi il **pulsante rosso** in
alto a destra nella pagina.

Se hai chiuso la scheda, avvia di nuovo PortWatch: riapre la pagina di quello già acceso. Fa
eccezione, su Windows, PortWatch avviato come amministratore, che per sicurezza non si può riaprire:
spegnilo prima di chiudere la scheda.

Se compare "Accesso negato", avvia di nuovo PortWatch: l'indirizzo cambia a ogni accensione.

## Aprire come amministratore

Come utente standard PortWatch funziona, ma alcune informazioni possono mancare: per esempio quale
programma usa le porte di altri utenti e, su Linux, le regole del firewall.

Per aprirlo sempre come amministratore premi l'ingranaggio, scegli **Avvio → Amministratore**, poi
spegni PortWatch e riaprilo. A ogni avvio Windows chiederà conferma, Linux la password; se rifiuti,
PortWatch si apre come utente standard.

Anche come amministratore puoi intervenire solo sui tuoi processi e, su Windows, non puoi riavviare
i servizi.

## Aggiornare

Premi l'ingranaggio, poi **Aggiornamenti → Cerca aggiornamenti**. PortWatch scarica la nuova
versione, la verifica e si riapre con le stesse impostazioni. Se qualcosa va storto, resta la
versione attuale.

## Disinstallare

- **Windows:** spegni PortWatch, poi elimina `portwatch.exe` e la cartella `.portwatch` nella tua
  cartella utente.
- **Linux:** fai clic destro sull'icona di PortWatch nel menu delle applicazioni e scegli
  **Disinstalla**. Impostazioni e log restano nella cartella `.portwatch` della tua cartella
  personale: se non ti servono, eliminala.

## Sicurezza e privacy

- La pagina è raggiungibile solo dal tuo computer ed è protetta da un codice che cambia a ogni avvio.
- PortWatch non invia dati all'esterno. Contatta GitHub solo quando cerchi o installi un
  aggiornamento.
- Puoi intervenire solo sui tuoi processi: quelli di sistema, quelli interni all'editor e PortWatch
  stesso sono esclusi.
- Le password riconosciute nei comandi dei processi vengono oscurate. Il riconoscimento non è
  infallibile: controlla prima di condividere una schermata.
- I messaggi dei servizi riavviati da PortWatch sono salvati nella cartella `.portwatch/logs` della
  tua cartella utente.

## Autore

Matteo Leopizzi

## Licenza

[MIT](LICENSE). I componenti di terzi inclusi nel programma hanno licenze proprie, riportate in
[THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES).
