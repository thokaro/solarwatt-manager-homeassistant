# SOLARWATT Manager für Home Assistant

[English README](../README.md) | **Deutsche Anleitung**

Die Integration verbindet einen SOLARWATT Manager Flex oder Rail mit Home Assistant. Du kannst lokale Live-Daten, Daten aus dem SOLARWATT Manager Portal oder beide Quellen gemeinsam verwenden. Für Batterie, Wallbox und Plug kannst du [Zeitpläne](#zeitpläne) direkt am Gerät prüfen und über die Karte oder eine Aktion bearbeiten.

## Voraussetzungen und Datenquellen

Als Mindestversion ist Home Assistant **2024.12.0** hinterlegt.

| Datenquelle | Zugang | Verfügbare Daten | Internet nötig |
| --- | --- | --- | --- |
| Lokaler SOLARWATT Manager | Host/IP und lokale Zugangsdaten | SOLARWATT Flow, lokale Gerätemetadaten und Diagnose | Nein |
| KiwiGrid Online | Benutzername/E-Mail und Passwort des SOLARWATT Manager Portals | KiwiGrid Flow, KiwiGrid Stats, unterstützte Portalgeräte und Steuerung | Ja |

Für den lokalen Betrieb muss die Firmware die Endpunkte `/rest/hems-configurator/energy-overview` und `/rest/hems-configurator/things` bereitstellen. EnergyManager pro wird über diese lokale Anbindung nicht unterstützt; die Portal-Anbindung kann für dort unterstützte Geräte dennoch genutzt werden.

Bei kombinierter Einrichtung arbeiten die Quellen unabhängig voneinander. Lokale Live-Werte können bei einem Portalausfall weiter aktualisiert werden. Welche Sensoren und Steuerungen verfügbar sind, hängt von den Daten ab, die dein Manager bzw. das Portal liefert.

## Installation

### Über den Marketplace ab Home Assistant 2026.11

1. Öffne **Einstellungen → Marketplace** und suche nach **SOLARWATT Manager**.
2. Wähle die Integration aus und klicke auf **Installieren**. Starte Home Assistant neu, falls du dazu aufgefordert wirst.
3. Richte die Verbindung unter **Einstellungen → Geräte & Dienste** ein. Bei der Übernahme einer vorhandenen HACS-Installation bleiben die Einstellungen erhalten.

### Über HACS bis Home Assistant 2026.10

1. Öffne HACS in Home Assistant.
2. Suche nach **SOLARWATT Manager**, gegebenenfalls mit dem Filter **Integration**.
3. Lade die Integration herunter. Das Repository ist in der HACS-Standardliste enthalten.
4. Starte Home Assistant neu.

### Manuell

1. Lade das Repository herunter.
2. Kopiere den Ordner `custom_components/solarwatt_manager` in das Konfigurationsverzeichnis von Home Assistant. Das Ergebnis muss `config/custom_components/solarwatt_manager/manifest.json` enthalten.
3. Starte Home Assistant neu.

## Verbindung einrichten

Öffne **Einstellungen → Geräte & Dienste → Integration hinzufügen** und suche nach **SOLARWATT Manager**. Mindestens eine Datenquelle muss vollständig eingerichtet sein.

### Lokaler SOLARWATT Manager

- **Host/IP:** Standard ist `energymanager.local`. Alternativ kannst du eine IPv4-Adresse oder einen Hostnamen angeben, bei Bedarf mit `:port`. Trage keine vollständige URL mit `http://` oder `https://` ein; die Integration probiert beide Protokolle automatisch.
- **Benutzername:** Vorbelegt ist `installer`. Diesen kannst du in der Regel unverändert lassen, auch wenn die lokale Weboberfläche nur ein Passwort abfragt.
- **Passwort:** Verwende das Passwort der lokalen Weboberfläche des Managers. Dies ist nicht das Passwort deines Portal-Kontos.

Home Assistant muss den Manager im lokalen Netzwerk erreichen können. Wenn `energymanager.local` nicht aufgelöst wird, verwende die IP-Adresse des Managers.

### KiwiGrid Online

Trage im Abschnitt **KiwiGrid Online (SOLARWATT Manager portal)** den Benutzernamen bzw. die E-Mail-Adresse und das Passwort deines Portal-Kontos ein. Beide Felder zusammen aktivieren die Online-Anbindung automatisch.

Für eine reine Portal-Installation kannst du die vorbelegten lokalen Werte `energymanager.local` und `installer` unverändert lassen und das lokale Passwort leer lassen. Diese ungenutzten Standardwerte werden dann ignoriert.

### Geräte auswählen

Wähle nach der Verbindungsprüfung die gewünschten Geräte aus. Lokaler Flow, KiwiGrid Flow, erkannte KiwiGrid-HEMS-Geräte einschließlich KiwiGrid Stats, Standortgeräte und Speicher sind standardmäßig ausgewählt, sofern vorhanden.

Die Auswahl kannst du später in den Optionen ändern. Für lokale Live-Sensoren und den kiwiOS-Versionssensor muss **SOLARWATT Flow** aktiviert sein. Für Portal-Batteriewerte muss das entsprechende Batteriegerät aktiviert sein.

## Optionen und Aktualisierung

Öffne die Optionen der Integration unter **Einstellungen → Geräte & Dienste → SOLARWATT Manager**. Verbindungseinstellungen können außerdem über **Neu konfigurieren** geändert werden. Neue Zugangsdaten werden vor dem Speichern geprüft.

| Einstellung | Standard bei neuer Einrichtung | Wirkung |
| --- | --- | --- |
| Lokales Update-Intervall | 15 Sekunden | Lokale Werte und SOLARWATT Flow |
| HEMS-Geräteintervall | 30 Sekunden | Physische Portalgeräte, etwa Batterie, Wallbox oder Schaltsteckdose |
| KiwiGrid-Flow-Intervall | Übernimmt zunächst das lokale Update-Intervall | Live-Energieflüsse aus dem Portal |
| KiwiGrid-Stats-Intervall | Übernimmt zunächst das HEMS-Geräteintervall | Tageswerte und regelmäßig aktualisierte Statistikwerte |
| Cache-Dauer des Benutzerprofils | 3600 Sekunden | Wiederverwendung des Portalprofils, einschließlich Währung |
| Schwellwert Energy-Änderung | 0,01 kWh | Energieänderungen erst ab dieser Differenz schreiben; `0` schreibt jedes Update |
| Power-unavailable-Schwellwert | 3 Abfragen | Kurzzeitig fehlende Leistungswerte überbrücken; `0` deaktiviert dies |

Alle Zeitintervalle einschließlich Profil-Cache erlauben **10 bis 3600 Sekunden**. Bestehende Installationen behalten ihre bisherigen Flow- und Stats-Intervalle, bis du sie änderst. Ein Stats-Intervall von beispielsweise `300` Sekunden verringert die Zahl der Statistikabfragen.

Beim Power-unavailable-Schwellwert `3` bleibt bei den ersten beiden aufeinanderfolgenden `unavailable`-Werten der letzte gültige Leistungswert stehen. Erst beim dritten wechselt der Sensor auf `unavailable`.

Monats- und Jahres-Energiesummen kombinieren zwischengespeicherte abgeschlossene Tage mit dem heutigen Wert. Korrekturen abgeschlossener Tage erscheinen beim nächsten täglichen Abruf. Monats- und Jahresquoten für Autarkie und Eigenverbrauch werden einmal täglich aktualisiert; heutige Quoten folgen dem Stats-Intervall. Nach Mitternacht aktualisiert jede Installation diese Tageswerte beim ersten Stats-Abruf nach einer eigenen, zufälligen Wartezeit von bis zu 30 Minuten; bis dahin bleiben die bisherigen Summen und Quoten stehen. Ein fehlgeschlagener Tagesabruf wird beim ersten Stats-Abruf nach frühestens 15 Minuten wiederholt. Neuladen der Integration leert diese täglichen Caches und den Profil-Cache.

## Zeitpläne

Die Zeitplanaktionen stehen ab **SOLARWATT Manager 2026.12.1** zur Verfügung. Richte den Portalzugang ein und wähle in den Optionen die gewünschten Geräte aus.

Unter **Gerät → Diagnose → Zeitplan** siehst du die zuletzt aus dem Portal gelesene Woche. Im Attribut **Wochenplan** kannst du den vollständigen Text kopieren. Eine leere Woche ergibt **Kein Zeitplan**. Scheitert ein Abruf während der Batteriemessung, erscheint **Portalstand nicht lesbar**.

Ab **2026.12.2** enthält **Wochenplan** deine eigenen Zeitfenster. Vom Optimierungsmodus gesteuerte Zeiten findest du unter **Automatische Zeitfenster**. Sie bleiben beim Zurücksetzen erhalten. Die Schedule Card ab **2026.12.2** zeigt sie separat an.

Liefert das Portal für denselben Tag ein Zeitfenster mehrfach mit exakt denselben Angaben, zählt es nur einmal. Das Lesen ändert nichts im Portal. Bei widersprüchlichen Überschneidungen bleibt das Speichern gesperrt.

### Dashboard-Karte einrichten

1. Öffne **Einstellungen → Marketplace → Über Link hinzufügen**. Gib `https://github.com/thokaro/solarwatt-schedule-card` ein und wähle **Hinzufügen**. Wähle bei Bedarf **Dashboard** als Typ.
2. Installiere **SOLARWATT Schedule Card** und lade den Browser neu. Für ältere Versionen siehe [Installation mit HACS](https://github.com/thokaro/solarwatt-schedule-card/blob/main/README.de.md#installation).
3. Bearbeite dein Dashboard, wähle **Karte hinzufügen → Manuell** und füge diese Konfiguration ein.

```yaml
type: custom:solarwatt-schedule-card
```

Wähle das Gerät und vergleiche den Plan vor dem Speichern mit dem Portal. **Bestätigte Änderungen im Portal können echte Geräte steuern.** Zum Ausprobieren mit Beispieldaten ergänze `demo: true`. Die Karte wird separat installiert und aktualisiert.

<img src="schedule-de.png" width="520" alt="Wochenübersicht der Browserdemo mit Ladezeiten und gehaltenem Ladezustand">

### Ohne Karte bearbeiten

Öffne **Entwicklerwerkzeuge → Aktionen → SOLARWATT Manager → Zeitplan als Text senden**. Wähle ein Gerät und aktiviere **Nur Vorschau**. Für eine Batterie kannst du im Feld **Wochenplan** diese zwei Zeilen ausprobieren.

```text
Mo–Fr 01:00–05:00 Laden
Mo–Fr 17:00–20:00 Halten
```

Du kannst Batteriezeiten minutengenau eingeben, etwa `Mi 03:00–03:05 Halten`.

Meldet das Portal zwei eigene Batteriezeiten mit gleichem Beginn und gleicher Betriebsart, aber unterschiedlichem Ende, siehst du beide Einträge. Prüfe zuerst den Portalstand. Solange die Bestätigung aussteht, bleibt das Senden gesperrt. Wenn du danach nur das längere Zeitfenster behalten möchtest, ersetze den betroffenen Tag in der Vorschau beispielsweise durch `Mi 03:00–03:45 Halten`. Prüfe vor dem Senden die ganze Woche. Ergänze weitere gewünschte Zeiten für Mittwoch in eigenen Zeilen. Alle Überschneidungen müssen aufgelöst sein.

Für Wallboxen und Plugs entfallen die Betriebsarten. Beim Speichern werden nur die genannten Tage ersetzt. Die Vorschau lässt den Portalplan unverändert. Nutze zum Beispiel `So löschen`, um alle Sonntagsfenster zu entfernen. [Weitere Aktionsbeispiele auf Englisch](schedules.md)

**⚠️ Prüfe nach einem Reset den gesamten Batteriezeitplan.** In einem Test mit der Battery vision three hat Home Assistant den leeren Zeitplan erstmals **4 Stunden, 11 Minuten und 44 Sekunden** nach dem Zurücksetzen erkannt. Die Wartezeit kann variieren. Bereits gelöschte Zeitfenster können wieder erscheinen. Sende die Änderung bei ausstehender Bestätigung nicht erneut. [Diskussion #25](https://github.com/thokaro/solarwatt-manager-homeassistant/discussions/25)

Nach dem Senden eines Batterieplans prüft die Integration die Woche erstmals nach etwa 15 Sekunden. Bei aktiviertem Zeitplansensor folgen bei Bedarf Prüfungen nach einer und fünf Minuten, anschließend im normalen Profilintervall. Über **Portalstand prüfen** kannst du den Plan jederzeit erneut abrufen. Bei Wallboxen und Plugs erfolgt die erste Prüfung sofort.

Solange die Bestätigung aussteht, sperrt die Integration weitere Zeitplanänderungen für dieses Gerät, auch über Automationen. Lesen, Vorschau und andere Geräte bleiben verfügbar. Bei Aktionen mit Antwort bedeutet `pending: true`, dass die Bestätigung noch aussteht. Nur `confirmed: true` bestätigt den erwarteten Benutzerplan. Die Integration sendet Änderungen nie automatisch erneut.

Vergleiche unter **Diagnose → Zeitplan** den ausgelesenen Wochenplan mit **Zuletzt gesendeter Zeitplan**. Dort erscheint nach dem Senden die gesamte eigene Woche, bei einem vollständigen Löschauftrag **Kein Zeitplan**. Eine Vorschau oder ein blockierter Versuch ändert das Attribut nicht. Beim Neuladen der Integration oder einem Neustart geht es verloren.

Bleibt die Bestätigung aus, nutze zuerst **Portalstand prüfen**. Mit **Sperre aufheben** und der anschließenden Bestätigung beendest du die lokale Prüfung für diesen Auftrag. Die Karte liest die Woche erneut und behält abweichende Entwürfe. **Der frühere Auftrag kann im Portal noch wirksam werden.** Die Freigabe sendet oder storniert keinen Auftrag. Ohne Karte kannst du die Aktion `solarwatt_manager.release_schedule_lock` mit der aktuellen `pending_id` aus `get_schedule` verwenden.

**Letzte Abweichung (s)** zeigt den letzten abweichenden Abruf seit dem Senden. **Löschung sichtbar nach (s)** erscheint, sobald der Benutzerplan leer ist. Die Sperre und die Messung enden bei Bestätigung oder beim ersten Abruf nach 24 Stunden. Auch ein Neustart oder Neuladen der Integration beendet beides. Prüfe danach den Portalstand, bevor du erneut speicherst.

## Notstromreserve einstellen

Bei unterstützten Cloud-Batterien lässt sich die **Notstromreserve** über die neue Zahlen-Entität einstellen. Für Werte größer als 0 % richtet sich die Untergrenze nach dem vom Gerät gemeldeten Mindestwert.

**0 % können auch bei einem höheren gemeldeten Mindestwert in der Integration eingestellt werden, einschließlich Automationen. Ob die API den Wert akzeptiert und übernimmt, ist weiterhin von der API abhängig. Bei einer Ablehnung bitte die SOLARWATT App verwenden.**

Der eingestellte Zielwert wird sofort als vorläufig angezeigt (`pending: true`); `confirmed_value` enthält den zuletzt bestätigten Wert. Nach erfolgreichem Schreiben wird der Batteriewert alle 5 Sekunden für höchstens 60 Sekunden abgefragt. Bei einem Fehler oder ausbleibender Bestätigung wird wieder der ausgelesene Wert angezeigt.

## Sensoren zuordnen

### Lokaler und Online-Energiefluss

**SOLARWATT Flow** enthält lokale Live-Werte. **KiwiGrid Flow** enthält die Live-Werte des Portals. Beide Geräte bleiben getrennt sichtbar.

| Sensorname | Bedeutung |
| --- | --- |
| PV Out | Aktuelle PV-Leistung |
| Consumption In | Aktuelle Verbrauchsleistung |
| Grid In / Grid Out | Netzbezug / Einspeisung |
| Battery In / Battery Out | Batterieladung / Entladung |
| Battery SoC | Ladezustand in Prozent, sofern geliefert |
| Grid Balance | Positiv bei Netzbezug, negativ bei Einspeisung |

Beim **lokalen** `Battery Balance` bedeutet ein positiver Wert Entladung und ein negativer Wert Ladung. Im **Online-Flow** hat `Battery Balance` das umgekehrte Vorzeichen. Dort liefert `Battery Balance EVCC` den invertierten Wert für evcc.

Die Einzelwerte für Bezug, Einspeisung, Ladung und Entladung sind nicht vorzeichenbehaftet. Lokale berechnete Sensoren teilen den Verbrauch außerdem in `Consumption From PV`, `Consumption From Grid` und `Consumption From Battery` auf.

Übernimm die tatsächlichen Entity-IDs aus **Entwicklerwerkzeuge → Zustände**. Home Assistant verwaltet die IDs; Beispiele müssen nicht mit deiner Installation übereinstimmen. Bestehende benutzerdefinierte IDs werden von der Integration nicht umbenannt.

### Portalgeräte und Steuerung

Je nach API-Daten erscheinen Batterien, Wechselrichter, PV-Anlagen, Zähler, Wallboxen, Schaltsteckdosen und Heizgeräte mit ihren Sensoren. Unterstützte Geräte erhalten zusätzlich einen Schalter oder eine Auswahl für den Optimierungsmodus: **Nicht optimiert**, **PV-optimiert**, **Abfahrtszeit** oder **Dynamischer Tarif**. Die Modusauswahl hängt von den gemeldeten Optimierungsmodi ab und ist auch ohne Ein-/Aus-Schaltfunktion verfügbar.

### Dynamischer Tarif

Ab Version 2026.11.2 erscheinen bei ausgewählten Portalgeräten automatisch die von der API unterstützten Tarifeinstellungen:

| Einstellung | Einheit | Bedeutung |
| --- | --- | --- |
| Tarifoptimierte Stunden pro Tag | h | Tägliche tarifoptimierte Betriebsdauer, 0 bis 24 Stunden |
| Ladeenergie im Tarifmodus | kWh | Energiewert für die Tarifoptimierung; 9 kWh werden als 9000 Wh übertragen |
| Ziel-Ladezustand im Tarifmodus | % | Ziel-SoC des Speichers, 0 bis 100 Prozent |

Wähle am Gerät zuerst **Dynamischer Tarif** und ändere danach die gewünschten Tarifwerte. In anderen Modi sind diese Eingaben nicht verfügbar. Fehlen von der API unterstützte Tarifwerte, wird das Schreiben abgelehnt. Nicht jedes Gerät unterstützt alle Felder. Tarifoptimierte Stunden sind eine eigene Einstellung und nicht die Mindestlaufzeit pro Tag. Für Ladeenergie und Uhrzeit im Abfahrtsmodus wähle weiterhin **Abfahrtszeit**.

Beispiel: Wähle an einer unterstützten Wallbox **Dynamischer Tarif** und setze **Ladeenergie im Tarifmodus** von `12` auf `9` kWh. Die Integration liest vor dem Schreiben die aktuelle Konfiguration und erhält die übrigen Einstellungen. **Optimierungseinstellungen zurücksetzen** stellt die vom Gerät gemeldeten Standardwerte für den aktiven Modus wieder her; der Modus bleibt erhalten. Im Tarifmodus werden keine Abfahrtswerte mitgesendet.

Nach dem Update die Integration neu laden. Vorhandene Entity-IDs und Unique IDs bleiben erhalten. Bestehende Zeitpläne werden nicht geändert; ihre Bearbeitung ist nicht Bestandteil dieser Erweiterung. Die neuen Werte verwenden die vorhandene Geräteabfrage und verursachen keine zusätzlichen regelmäßigen API-Aufrufe.

### Batterie und Notstrom

Wenn das Portal die Felder liefert, erscheinen auf dem Batteriegerät unter anderem:

| Sensorname | Bedeutung |
| --- | --- |
| Backup Active | Notstrom aktuell aktiv: Text `"true"` oder `"false"` |
| Backup Available | Notstromfähigkeit verfügbar, nicht zwingend aktiv |
| Backup State Of Charge | Notstromreserve in Prozent |
| State Of Charge | Aktueller Ladezustand in Prozent |
| Mode | Vom Portal gemeldeter Betriebsmodus |

Die Backup-Flags sind normale Textsensoren, keine Binärsensoren. Sie folgen dem HEMS-Geräteintervall. Bei einem Verbindungsfehler können zwischengespeicherte Werte stehen bleiben und bestätigen dann keinen aktuellen Notstromzustand.

Beispiel für den YAML-Editor einer Automation; ersetze die Entity-ID durch deinen Sensor:

```yaml
alias: Batterie meldet Notstrom
triggers:
  - trigger: state
    entity_id: sensor.your_battery_backup_active
    from: "false"
    to: "true"
actions:
  - action: persistent_notification.create
    data:
      title: Notstrom aktiv
      message: Die Batterie meldet aktiven Notstrombetrieb.
mode: single
```

Durch `from: "false"` wird beim erstmaligen Verfügbarwerden mit Zustand `"true"` keine Meldung ausgelöst.

### SOLARWATT Vision über Modbus und angepasster Speicher-SoC

Die Integration [nathanmarlor/foxess_modbus](https://github.com/nathanmarlor/foxess_modbus) unterstützt SOLARWATT Vision inzwischen offiziell. Für die direkte Modbus-Anbindung und unterstützte Steuerfunktionen verwende die Einrichtungshinweise dieses Projekts. Ein separater Fork ist für die Vision-Unterstützung nicht mehr erforderlich. Diese Unterstützung stellen wir in den [Release-Hinweisen zu 2026.11.2](https://github.com/thokaro/solarwatt-manager-homeassistant/releases/tag/2026.11.2) besonders vor.

Aus dem FoxESS-SoC kannst du mit folgendem Template-Sensor einen um die Speicherreserve angepassten SOLARWATT-SoC berechnen. Füge das Beispiel in deine `configuration.yaml` ein. Falls bereits ein `template:`-Abschnitt vorhanden ist, ergänze dort den Sensor, statt einen zweiten gleichnamigen Abschnitt anzulegen.

```yaml
template:
  - sensor:
      - name: "SOLARWATT Speicher SoC"
        unique_id: solarwatt_speicher_soc
        unit_of_measurement: "%"
        device_class: battery
        state_class: measurement
        availability: "{{ is_number(states('sensor.foxess_battery_soc')) }}"
        state: >
          {% set reserve = 10 %}
          {% set fox = states('sensor.foxess_battery_soc') | float %}
          {% set solarwatt = ((fox - reserve) / (100 - reserve)) * 100 %}
          {{ solarwatt | clamp(0, 100) | round(0) }}
```

Ersetze `sensor.foxess_battery_soc` an beiden Stellen durch die tatsächliche Entity-ID deines FoxESS-SoC-Sensors. Passe `reserve` an die im EnergyManager konfigurierte Speicherreserve an; im Beispiel sind es `10` Prozent. Der Wert muss mindestens `0` und kleiner als `100` sein. Das Beispiel bildet somit 10 % auf 0 % und 100 % auf 100 % ab und begrenzt das Ergebnis auf 0 bis 100 %. Liefert der Quellsensor keinen numerischen Wert, ist der Template-Sensor nicht verfügbar.

## Statistiken und Energie-Dashboard

**KiwiGrid Stats** bündelt Tages-, Monats- und Jahresstatistiken. Für geeignete Jahres-Energiesensoren erzeugt die Integration zusätzliche **Total**-Sensoren mit `state_class: total_increasing`. Sie übernehmen den Vorjahresstand beim Jahreswechsel und speichern diesen über Neustarts hinweg.

Korrigiert das Portal einen Jahreswert nach unten, hält der Total-Sensor den bisherigen Höchstwert, bis die Berechnung diesen wieder erreicht. Explizite Kalibrierungen können den angezeigten Wert dennoch senken.

Verwende für das Energie-Dashboard passende kumulative Energiesensoren in kWh. Die Leistungswerte in W aus den Flow-Geräten sind keine Energiezähler. Welche Total-Sensoren zu Netzbezug, Einspeisung oder Batterie passen, hängt von den verfügbaren Daten deiner Anlage ab.

### Frühere Jahre berücksichtigen

Die Aktion `calculate_all_stats_values` liest abgeschlossene Vorjahre und speichert deren Summe als Offset für alle registrierten Statistik-Total-Sensoren. Das aktuelle Jahr stammt bereits vom laufenden Jahressensor. Die Berechnung läuft im Hintergrund; einzelne historische Anfragen können bis zu fünf Minuten dauern.

```yaml
action: solarwatt_manager.calculate_all_stats_values
data:
  max_years: 20
```

Für einen ausgewählten Sensor:

```yaml
action: solarwatt_manager.calculate_stats_value
target:
  entity_id: sensor.kiwigrid_stats_total_consumption_workconsumed
data:
  max_years: 3
```

Im Jahr 2026 liest `max_years: 3` höchstens 2025, 2024 und 2023. Die Suche endet früher, wenn kein Wert zurückgegeben wird.

### Total-Wert kalibrieren

Mit `value` gibst du den gewünschten angezeigten Total-Wert in kWh vor:

```yaml
action: solarwatt_manager.set_stats_value
target:
  entity_id: sensor.kiwigrid_stats_total_consumption_workconsumed
data:
  value: 12345.67
```

Alternativ setzt `offset: 1000` direkt einen Zuschlag von 1000 kWh. Verwende entweder `value` oder `offset`. Der gespeicherte Offset ist als Sensorattribut sichtbar. Um nur diese Kalibrierung zu entfernen:

```yaml
action: solarwatt_manager.reset_stats_value
target:
  entity_id: sensor.kiwigrid_stats_total_consumption_workconsumed
```

## Firmware und Diagnose

Die Integration liest optional die Gateway-Informationen des lokalen Managers. Die kiwiOS-Version erscheint in den Geräteinformationen des Managers und als Diagnosesensor **kiwiOS-Version** auf **SOLARWATT Flow**. Die Seriennummer wird in den Geräteinformationen hinterlegt.

Gateway-Informationen werden beim Laden, über **Daten aktualisieren** und automatisch nach 24 Stunden beim nächsten Coordinator-Update abgefragt. Auch ein fehlgeschlagener Abruf wartet bis zum nächsten automatischen Versuch 24 Stunden; ein manueller Abruf bleibt möglich. Ein fehlender optionaler Gateway-Endpunkt verhindert die Energieaktualisierung nicht.

## Probleme beheben

| Problem | Prüfen |
| --- | --- |
| Lokaler Manager nicht erreichbar | Host/IP, Erreichbarkeit aus dem Home-Assistant-Netz und unterstützte Firmware prüfen; bei Namensauflösungsproblemen die IP verwenden |
| Anmeldung lokal fehlgeschlagen | Passwort der lokalen Weboberfläche und Benutzer `installer` prüfen |
| Anmeldung am Portal fehlgeschlagen | Portal-Zugangsdaten prüfen; bei abgelehnten Zugangsdaten die erneute Authentifizierung in Home Assistant durchführen |
| Sensoren fehlen | Gerät in den Optionen aktivieren; prüfen, ob die Datenquelle das benötigte Feld liefert |
| Monats- oder Jahresquote bleibt gleich | Diese Quoten werden einmal täglich aktualisiert |
| kiwiOS-Version fehlt | SOLARWATT Flow aktivieren und Daten aktualisieren; der optionale Gateway-Endpunkt muss vorhanden sein |
| Werte bleiben bei einer Störung stehen | Letzte gültige Daten können zwischengespeichert bleiben; Diagnose und Verbindungsstatus prüfen |

Für Fehlerberichte nutze die [GitHub Issues](https://github.com/thokaro/solarwatt-manager-homeassistant/issues). Nenne Integrationsversion, Firmware, verwendete Datenquellen und Schritte zum Nachstellen. Diagnose-Downloads anonymisieren Kennungen und entfernen Zugangsdaten, persönliche Bezeichnungen und Standortdaten; numerische Messwerte und Statusangaben bleiben enthalten.

## Weitere Dokumentation

- [evcc einrichten](evcc-guide-german.md)
- [KiwiGrid-Datenpunkte](kiwigrid-items.md)
- [Englische README mit weiteren technischen Details](../README.md)
- [Änderungen und Release-Hinweise](../CHANGELOG.md)

Das Projekt ist unabhängig von Solarwatt GmbH und steht unter der Apache License 2.0.
