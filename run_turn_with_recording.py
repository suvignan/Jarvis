import base64, json, requests, sys
p=r'c:/Users/srisu/Downloads/recording.webm'
with open(p,'rb') as f:
    b=base64.b64encode(f.read()).decode('ascii')
body={'capture_seconds':5,'playback':False,'language':'en','audio_data':b}
resp=requests.post('http://127.0.0.1:8002/api/voice/turn', json=body, timeout=180)
print('status', resp.status_code)
print(resp.text)
