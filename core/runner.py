"""One runner, independent monitors, durable delivery checkpoints and dry-run mode."""
import argparse
import logging
import os
import time
from datetime import datetime, timezone
from core import config
from core.http import HTTP, FetchError
from core.storage import State, private_key
from core.telegram import Event, Telegram
from monitors import epic, bitcoin, steam, releases, optional, giveaways

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
# httpx INFO logs include full Telegram URLs containing the bot token.
for logger_name in ('httpx','httpcore'):
    logging.getLogger(logger_name).setLevel(logging.CRITICAL)
log=logging.getLogger(__name__)


def registered(secret):
    specs=[]
    if config.flag('ENABLE_BTC',True):
        specs.append(('btc','btc',3600,bitcoin.check))
    if config.flag('ENABLE_EPIC',True):
        specs.append(('epic','epic',3600,lambda h,o,n: epic.check(h,o,n,reminders=config.flag('EPIC_EXPIRY_REMINDERS',True),upcoming=config.flag('EPIC_UPCOMING',False))))
    if config.flag('ENABLE_STEAM',False):
        specs.append(('steam','steam',6*3600,steam.check))
    if config.flag('ENABLE_GOG',False):
        specs.append(('gog','gog',6*3600,giveaways.check))
    repos=config.csv('GITHUB_RELEASE_REPOS','g8row/PhotosBackup,SideStore/SideStore,LiveContainer/LiveContainer') if config.flag('ENABLE_RELEASES',True) else []
    if len(repos)>20:
        raise ValueError('Too many monitored repositories')
    for repo in repos:
        key='release:'+private_key(secret,repo.lower())[:32]
        specs.append((key,'release',3600,lambda h,o,n,r=repo: releases.check(h,o,n,r,config.flag('GITHUB_PRERELEASES',False))))
    for env,kind,interval,fn in [('UPTIME_MONITORS_JSON','uptime',3600,optional.uptime),('RSS_MONITORS_JSON','feed',6*3600,optional.feed),('PRICE_MONITORS_JSON','price',6*3600,optional.price),('EVENT_MONITORS_JSON','event',3600,optional.event_feed),('USAGE_MONITORS_JSON','usage',6*3600,optional.usage)]:
        for item in config.objects(env):
            # Secret-derived keys avoid exposing names or URLs in a public state branch.
            key=kind+':'+private_key(secret,str(item.get('name',''))+'|'+str(item.get('url','')))[:32]
            specs.append((key,kind,interval,lambda h,o,n,c=item,f=fn:f(h,o,n,c,secret)))
    if len(specs)>35 or len({s[0] for s in specs})!=len(specs):
        raise ValueError('Too many or duplicate monitor configurations')
    return specs


def execute(state,http,telegram,specs,now,mode):
    dry=mode!='live'
    failures=0; checked=0; generated=0
    for key,kind,default_interval,fn in specs:
        old=state.data['monitors'].get(key,{})
        health=state.data['health'].get(key,{})
        # A failed attempt retries at the next hourly run, not six hours later.
        interval=old.get('interval',default_interval)
        if mode=='live' and interval>3600 and not health.get('failures') and now-health.get('last_ok',0)<interval-120:
            continue
        try:
            events,new=fn(http,old,now)
            checked+=1; generated+=len(events)
            chats=config.recipients(kind)
            if not dry and not chats:
                raise ValueError('Missing chat destination')
            for event in events:
                telegram.deliver(state,key,event,chats,now,dry)
            state.data['monitors'][key]=new
            state.data['health'][key]={'last_ok':now,'failures':0,'checks':health.get('checks',0)+1,'alerts':state.data['health'].get(key,{}).get('alerts',0)}
            state.save()
            log.info('%s: check completed (%d candidate events)',kind,len(events))
        except Exception as exc:
            # Avoid exception messages/tracebacks that could include private URLs or tokens.
            failures+=1
            state.data['health'][key]={**state.data['health'].get(key,{}),'failures':health.get('failures',0)+1}
            state.save()
            if isinstance(exc, FetchError):
                # FetchError messages are deliberately constructed without URLs,
                # response bodies, credentials or arbitrary exception text.
                log.error('%s: check failed (%s: %s)', kind, type(exc).__name__, str(exc))
            else:
                log.error('%s: check failed (%s)',kind,type(exc).__name__)
            if mode=='live' and state.data['health'][key]['failures']>=3:
                try:
                    telegram.deliver(state,key,Event('failure:'+str(health.get('last_ok',0)),f'⚠️ <b>AUTOMATION HEALTH</b>\n\n{kind.upper()} has failed three or more consecutive checks. Review GitHub Actions logs.'),config.recipients('health'),now)
                except Exception:
                    log.error('Failure notification could not be sent')
    if mode=='live' and config.flag('ENABLE_HEALTH_REPORT',True):
        # First successful week is reported on Sunday (UTC); retry within that day on failure.
        dt=datetime.fromtimestamp(now,timezone.utc)
        if dt.weekday()==6:
            week=dt.strftime('%G-W%V'); old=state.data['monitors'].get('health_report',{})
            if old.get('week')!=week:
                lines=['📋 <b>AUTOMATION HEALTH · WEEKLY</b>','']
                for kind in sorted({x[1] for x in specs}):
                    keys=[x[0] for x in specs if x[1]==kind]
                    good=sum(1 for k in keys if state.data['health'].get(k,{}).get('last_ok') and not state.data['health'].get(k,{}).get('failures') and now-state.data['health'][k]['last_ok']<8*3600)
                    total_checks=sum(state.data['health'].get(k,{}).get('checks',0) for k in keys)
                    total_alerts=sum(state.data['health'].get(k,{}).get('alerts',0) for k in keys)
                    previous=old.get('totals',{}).get(kind,[0,0])
                    lines.append(f'{kind.upper()}: {good}/{len(keys)} checks healthy · {max(0,total_checks-previous[0])} checks, {max(0,total_alerts-previous[1])} deliveries')
                    if kind=='uptime':
                        down=sum(bool(state.data['monitors'].get(k,{}).get('down')) for k in keys)
                        lines.append(f'Services currently unreachable: {down}')
                try:
                    telegram.deliver(state,'health',Event(week,'\n'.join(lines),'https://github.com/abaan0/telegram-automations/actions','View workflow history'),config.recipients('health'),now)
                    state.data['monitors']['health_report']={'week':week,'totals':{kind:[sum(state.data['health'].get(k,{}).get('checks',0) for k,c,_,_ in specs if c==kind),sum(state.data['health'].get(k,{}).get('alerts',0) for k,c,_,_ in specs if c==kind)] for kind in {x[1] for x in specs}}}
                except Exception:
                    failures+=1; log.error('Weekly health delivery failed')
    if mode=='test' and not failures and checked:
        for chat in config.recipients('health'):
            telegram.send(chat,Event('test',f'✅ <b>TELEGRAM AUTOMATIONS · V2 TEST</b>\n\n{checked} monitor checks succeeded.\n{generated} candidate alerts detected.\nNo live alert state changed.'))
        if not config.recipients('health'):
            raise ValueError('TELEGRAM_CHAT_ID required for test')
    if not dry:
        state.prune(now); state.save()
    return failures


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--mode',choices=['dry-run','test','live'],default='dry-run'); args=parser.parse_args()
    token=os.getenv('BOT_TOKEN','')
    if args.mode!='dry-run' and not token:
        log.error('BOT_TOKEN is required'); return 2
    secret=os.getenv('STATE_KEY') or token or 'local-preview-only'
    http=HTTP()
    try:
        state=State(config.state_path(),readonly=args.mode!='live')
        specs=registered(secret)
        result=execute(state,http,Telegram(token,http.client,state_secret=secret),specs,time.time(),args.mode)
        return int(result>0)
    except Exception as exc:
        log.error('Runner initialization or execution failed (%s)',type(exc).__name__); return 2
    finally:
        http.close()


if __name__=='__main__':
    raise SystemExit(main())
