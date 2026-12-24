"""Offline regression checks. Run with the ORION virtual environment."""
from unittest.mock import patch,Mock,AsyncMock
from types import SimpleNamespace
from core import shortcuts as sc,music,transport,flows

import asyncio
store={}
def save(k,v):store[k]=v.copy()
def load(k,v):return store.get(k,v).copy()
c=SimpleNamespace(run=Mock(return_value="Opened"))
def run(t):return sc.perform(sc.plan(t),t,c,None)
with patch.object(flows,'load',load),patch.object(flows,'save',save):
    assert run('save workflow study to open Notepad then start focus for twenty five minutes').startswith('Saved')
    run('run workflow study')
    assert c.run.call_count==2
    assert run('save workflow bad to open Notepad then delete emails').startswith('Try')
    assert c.run.call_count==2
with patch.object(music,'load',load),patch.object(music,'save',save):
    assert run('remember song test as Jealousy by Baaghi').endswith('saved.')
    with patch.object(music,'search',return_value=[('abc','title one'),('def','title two')]),patch.object(music.webbrowser,'open',return_value=True),patch.object(music,'check',side_effect=['PLAYING','PAUSED','PLAYING','UNKNOWN']):
        assert run('play test on YouTube').startswith('Playing')
        assert run('pause music').startswith('Paused')
        assert run('resume youtube').startswith('Playing')
        assert 'verify' in run('play the next result')
async def check():
    s=SimpleNamespace(source_app_user_model_id='Chrome',try_get_media_properties_async=AsyncMock(return_value=SimpleNamespace(title='Example title')))
    manager=Mock()
    manager.get_sessions.return_value=[s]
    assert await transport.session(manager,'Example title')==s
    assert await transport.session(manager,'Different song') is None
    manager.get_sessions.return_value=[s,s]
    assert await transport.session(manager,'Example title') is None
asyncio.run(check())
print("Local tests passed")
import json
fake=Mock()
fake.read.return_value=json.dumps({'videoRenderer':{'lengthText':{},'videoId':'12345678901','title':{'runs':[{'text':'Blinding Lights by Another Artist'}]}}}).replace('"lengthText": {}','"lengthText": {"a":1}')
fake.read.return_value=fake.read.return_value.encode()
with patch('core.music.urlopen') as u:
    u.return_value.__enter__.return_value=fake
    assert not music.resolve('blinding lights by the weeknd')
    assert music.resolve('blinding lights by another artist')
print('Artist checks passed')

from core.tools import Tools
owner=SimpleNamespace(confirm=Mock(return_value=False),reminders=Mock(items=[{"text":"study"}]))
assert Tools.cancel_reminders(owner,"all")=="No reminders cancelled."
owner.reminders.remove.assert_not_called()
assert sc.plan("open youtube and play music then send email")=="unsupported"
print("Confirmation and mixed command checks passed")
