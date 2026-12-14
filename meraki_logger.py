import meraki
import argparse
import csv
import json
import os
import threading
import time
from datetime import datetime, timezone

# BASIC INFO FOR DASH + API
API_KEY = 
ORG_ID = 1338497
NETWORK_ID = 'L_3705899543372510341'
INTERFERER_NETWORK_ID = ''


# csv columns
STATUS_FIELDS = ['timestamp', 'serial', 'model', 'band', 'channel', 'channelWidth', 'power',
                 'clients_5min', 'network']
UTIL_FIELDS = ['timestamp', 'serial', 'model', 'band', 'channel', 'wifi_pct', 'nonwifi_pct',
               'total_pct', 'network']
EVENT_FIELDS = ['occurredAt', 'deviceSerial', 'deviceName', 'type', 'category',
                'description', 'clientDescription', 'eventData', 'network']


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def write_csv(path, fields, rows):
    # add rows to the csv, only write the header if the file is new
    if not rows:
        return
    newFile = not os.path.exists(path)
    with open(path, 'a', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        if newFile:
            writer.writeheader()
        writer.writerows(rows)


def default_networks():
    return [n for n in [NETWORK_ID, INTERFERER_NETWORK_ID] if n]


def list_networks(dashboard):
    # prints every network in the org + how many APs are in it
    nets = dashboard.organizations.getOrganizationNetworks(ORG_ID, total_pages='all')
    devices = dashboard.organizations.getOrganizationDevices(
        ORG_ID, productTypes=['wireless'], total_pages='all')
    apCount = {}
    for d in devices:
        apCount[d['networkId']] = apCount.get(d['networkId'], 0) + 1
    print(f"{'network id':<26} {'APs':>3}  name  (products)")
    for n in nets:
        print(f"{n['id']:<26} {apCount.get(n['id'], 0):>3}  {n['name']}  ({', '.join(n.get('productTypes', []))})")


def wireless_networks(dashboard):
    # every network that has at least one AP in it
    devices = dashboard.organizations.getOrganizationDevices(
        ORG_ID, productTypes=['wireless'], total_pages='all')
    return sorted({d['networkId'] for d in devices})


def pick_networks(dashboard, netIDs=None):
    # use the networks passed in, otherwise the ones at the top,
    # otherwise just grab every network with an AP
    if netIDs:
        return netIDs
    if INTERFERER_NETWORK_ID:
        return default_networks()
    return wireless_networks(dashboard)


def get_aps(dashboard, netIDs):
    # {serial: {network, model, name}} for every AP in these networks
    if isinstance(netIDs, str):
        netIDs = [netIDs]
    netIDs = [n for n in netIDs if n]   # skip blank ones
    devices = dashboard.organizations.getOrganizationDevices(
        ORG_ID, networkIds=list(netIDs), productTypes=['wireless'], total_pages='all'
    )
    return {d['serial']: {'network': d['networkId'], 'model': d.get('model', ''),
                          'name': d.get('name') or d['serial']} for d in devices}


def short_band(band):
    # '2.4 GHz' -> '2.4', '5 GHz' -> '5'
    return str(band).split()[0]


def device_status(dashboard, aps):
    # channel, width, power and client count for each AP, one row per band
    ts = now()
    apNet = []
    for serial, ap in aps.items():
        status = dashboard.wireless.getDeviceWirelessStatus(serial)

        # clients over the last 5 min, both bands together
        clientCount = None
        try:
            clientCount = len(dashboard.devices.getDeviceClients(serial, timespan=300))
        except meraki.APIError:
            pass

        # every ssid on a band uses the same radio so just grab one per band
        seenBands = set()
        for ssid in status.get('basicServiceSets', []):
            band = ssid.get('band')
            if band in seenBands or ssid.get('channel') is None:
                continue
            seenBands.add(band)
            apNet.append({
                'timestamp': ts,
                'serial': serial,
                'model': ap['model'],
                'band': band,
                'channel': ssid.get('channel'),
                'channelWidth': ssid.get('channelWidth'),
                'power': ssid.get('power'),
                'clients_5min': clientCount,
                'network': ap['network'],
            })
    return apNet


def print_status(apNet):
    # one line per poll with each AP's 2.4 and 5 channel
    byAP = {}
    for row in apNet:
        ap = byAP.setdefault(row['serial'], {'model': row['model'] or row['serial'],
                                             'clients': row['clients_5min']})
        ap[short_band(row['band'])] = row['channel']
    parts = [f"{ap['model']}: 2.4 ch {ap.get('2.4', '-')}, 5 ch {ap.get('5', '-')} ({ap['clients']} clients)"
             for ap in byAP.values()]
    if parts:
        print(f"[{apNet[0]['timestamp']}] " + '  |  '.join(parts))


def print_util(utilRows, aps):
    # one line per AP with util on both bands
    byAP = {}
    for row in utilRows:
        byAP.setdefault(row['serial'], {})[short_band(row['band'])] = row
    for serial, bands in byAP.items():
        parts = []
        for b in ('2.4', '5'):
            row = bands.get(b)
            if row is None:
                parts.append(f'{b}: no data')
            else:
                parts.append(f"{b} ch {row['channel']}: {row['total_pct']}% "
                             f"(wifi {row['wifi_pct']}%, non-wifi {row['nonwifi_pct']}%)")
        model = aps.get(serial, {}).get('model', serial)
        ts = next(iter(bands.values()))['timestamp']
        print(f'[{ts}] UTIL {model}  ' + '  |  '.join(parts))


def poll_util(dashboard, aps, lastChan):
    # util per AP per band, averaged over the last 5 min
    # meraki only gives it in 5 min chunks so no point pulling it faster
    ts = now()
    utils = dashboard.wireless.getOrganizationWirelessDevicesChannelUtilizationByDevice(
        ORG_ID, networkIds=sorted({ap['network'] for ap in aps.values()}), serials=list(aps),
        timespan=300, interval=300, total_pages='all'
    )
    utilRows = []
    for util in utils:
        serial = util.get('serial')
        for bandUtil in util.get('byBand', []):
            band = short_band(bandUtil.get('band'))
            utilRows.append({
                'timestamp': ts,
                'serial': serial,
                'model': aps.get(serial, {}).get('model', ''),
                'band': band,
                'channel': lastChan.get((serial, band)),
                'wifi_pct': bandUtil.get('wifi', {}).get('percentage'),
                'nonwifi_pct': bandUtil.get('nonWifi', {}).get('percentage'),
                'total_pct': bandUtil.get('total', {}).get('percentage'),
                'network': util.get('network', {}).get('id'),
            })
    return utilRows


def poll_events(dashboard, net, startingAfter):
    # wireless event log, only stuff newer than startingAfter
    eventLog = dashboard.networks.getNetworkEvents(
        net, productType='wireless', startingAfter=startingAfter, perPage=1000
    )
    events = eventLog.get('events', [])
    for event in events:
        event['eventData'] = json.dumps(event.get('eventData', {}))
        event['network'] = net
    return events


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Log Meraki AP channels to CSV')
    parser.add_argument('--network', nargs='+', default=None,
                        help='network IDs to log (default: every network with an AP)')
    parser.add_argument('--list-networks', action='store_true',
                        help='print all networks in the org and quit')
    parser.add_argument('--interval', type=int, default=30, help='seconds between channel polls')
    parser.add_argument('--event-interval', type=int, default=60, help='seconds between event log pulls')
    parser.add_argument('--util-interval', type=int, default=300, help='seconds between util pulls')
    parser.add_argument('--tag', default=datetime.now().strftime('run_%m%d_%H%M'),
                        help='name for this run, defaults to the start time so each run gets new files')
    parser.add_argument('--outdir', default='logs')
    args = parser.parse_args()

    dashboard = meraki.DashboardAPI(
        API_KEY,
        output_log=False, print_console=False, suppress_logging=True,
    )

    if args.list_networks:
        list_networks(dashboard)
        raise SystemExit

    netIDs = pick_networks(dashboard, args.network)

    os.makedirs(args.outdir, exist_ok=True)
    statusCSV = os.path.join(args.outdir, f'status_{args.tag}.csv')
    eventsCSV = os.path.join(args.outdir, f'events_{args.tag}.csv')
    utilCSV = os.path.join(args.outdir, f'util_{args.tag}.csv')
    markersCSV = os.path.join(args.outdir, f'markers_{args.tag}.csv')

    aps = get_aps(dashboard, netIDs)
    print(f'[{now()}] logging {len(aps)} AP(s) across {len(netIDs)} network(s), tag={args.tag}')
    for serial, ap in aps.items():
        print(f"    {ap['model']} {ap['name']}  {serial}  ({ap['network']})")

    # type a note + enter while it runs to mark something (like "blast")
    def get_markers():
        while True:
            try:
                note = input().strip()
            except (EOFError, OSError):
                return
            write_csv(markersCSV, ['timestamp', 'marker', 'note'],
                      [{'timestamp': now(), 'marker': 'manual', 'note': note}])
            print(f'[{now()}] >>> MARKER: {note or "(no note)"}')

    threading.Thread(target=get_markers, daemon=True).start()
    print('type a note to log a marker. i.e downloading game, blasting traffic, etc. \n')

    lastChan = {}
    lastEventTime = {n: now() for n in netIDs}   # newest event seen per network
    seen = set()                                 # events already written to the csv
    lastEventPull = 0
    lastUtilPull = 0

    try:
        while True:
            try:
                apNet = device_status(dashboard, aps)
                write_csv(statusCSV, STATUS_FIELDS, apNet)
                print_status(apNet)

                # check if any AP changed channel since last poll
                for row in apNet:
                    key = (row['serial'], short_band(row['band']))
                    if key in lastChan and lastChan[key] != row['channel']:
                        print(f"[{row['timestamp']}] *** CHANNEL CHANGE {row['model']} {row['serial']} {row['band']}: "
                              f"{lastChan[key]} -> {row['channel']}")
                    lastChan[key] = row['channel']

                if time.time() - lastEventPull >= args.event_interval:
                    for net in netIDs:
                        events = poll_events(dashboard, net, lastEventTime[net])

                        # meraki keeps sending back the last event, so skip ones already saved
                        newEvents = []
                        for event in events:
                            key = (event['occurredAt'], event.get('deviceSerial'), event.get('type'))
                            if key not in seen:
                                seen.add(key)
                                newEvents.append(event)
                        write_csv(eventsCSV, EVENT_FIELDS, newEvents)
                        # print channel change events w/ meraki's reason
                        for event in newEvents:
                            if 'channel_change' in str(event.get('type', '')):
                                data = json.loads(event.get('eventData') or '{}')
                                print(f"[{event['occurredAt']}] >>> RRM EVENT {event.get('deviceName')}: "
                                      f"{data.get('oldChan')} -> {data.get('newChan')} |{data.get('rrmReason', '')}")
                        if events:
                            lastEventTime[net] = max(event['occurredAt'] for event in events)
                    lastEventPull = time.time()

            except Exception as e:
                # if wifi drops or the api errors just print it and keep going
                print(f'[{now()}] poll failed: {e}')

            # separate try so a util error doesn't stop the channel logging
            if time.time() - lastUtilPull >= args.util_interval:
                try:
                    utilRows = poll_util(dashboard, aps, lastChan)
                    write_csv(utilCSV, UTIL_FIELDS, utilRows)
                    print_util(utilRows, aps)
                except Exception as e:
                    print(f'[{now()}] util pull failed: {e}')
                lastUtilPull = time.time()

            time.sleep(args.interval)

    except KeyboardInterrupt:
        print(f'\n[{now()}] stopped. data in {statusCSV}, {utilCSV} and {eventsCSV}')