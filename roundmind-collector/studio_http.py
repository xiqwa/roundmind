"""Attach the same viewer to the project's existing loopback FastAPI server."""
import tempfile
from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from studio_observe import MAX_QUERY, ObservationError, ObservationStore
from studio_server import MIMES, MAX_DEMO, HOME, UserError, import_demo, web_files

def mount_studio(app):
    files=web_files()
    if '/studio.html' not in files:
        return
    files['/']=files['/studio.html']
    observations=ObservationStore(files)

    async def asset(request: Request):
        path=files.get(request.url.path)
        if path is None:
            return Response(status_code=404)
        headers={'Cache-Control':'no-store','X-Frame-Options':'DENY','Cross-Origin-Resource-Policy':'same-origin'}
        if path.suffix=='.gz':
            headers['Content-Encoding']='gzip'
        return FileResponse(path,media_type=MIMES[path.suffix],headers=headers)

    for url in files:
        app.add_api_route(url,asset,methods=['GET','HEAD'],include_in_schema=False)

    @app.get('/alive',include_in_schema=False)
    def alive():
        return Response(status_code=204)

    def same_origin(request):
        origin=request.headers.get('origin')
        return ((not origin or origin==str(request.base_url).rstrip('/'))
                and request.headers.get('sec-fetch-site') in (None,'same-origin'))

    @app.post('/api/observation',include_in_schema=False)
    async def observation(request: Request):
        headers={'Cache-Control':'no-store','Cross-Origin-Resource-Policy':'same-origin'}
        if not same_origin(request):
            return JSONResponse({'error':'仅限本机页面使用。'},status_code=403,headers=headers)
        if request.headers.get('content-type','').split(';',1)[0].strip().lower()!='application/json':
            return JSONResponse({'error':'请使用 application/json。'},status_code=415,headers=headers)
        raw=bytearray()
        async for chunk in request.stream():
            if len(raw)+len(chunk)>MAX_QUERY:
                return JSONResponse({'error':'观测请求过大。'},status_code=413,headers=headers)
            raw.extend(chunk)
        try:
            result=await run_in_threadpool(observations.query,raw)
        except ObservationError as exc:
            return JSONResponse({'error':str(exc)},status_code=exc.code,headers=headers)
        return JSONResponse(result,headers=headers)

    @app.post('/import',include_in_schema=False)
    async def local_import(request: Request):
        if not same_origin(request):
            return JSONResponse({'error':'请从本机页面打开录像。'},status_code=403)
        scratch=HOME.parent/'tmp'
        scratch.mkdir(exist_ok=True)
        try:
            with tempfile.SpooledTemporaryFile(max_size=2**22,dir=scratch) as stream:
                total=0
                async for chunk in request.stream():
                    total+=len(chunk)
                    if total>MAX_DEMO:
                        return JSONResponse({'error':'录像超过 2 GiB。'},status_code=413)
                    stream.write(chunk)
                stream.seek(0)
                data=await run_in_threadpool(import_demo,stream,total,observations)
            return Response(content=data,media_type='application/json',headers={'Content-Encoding':'gzip','Cache-Control':'no-store'})
        except UserError as exc:
            return JSONResponse({'error':str(exc)},status_code=422)
        except Exception:
            return JSONResponse({'error':'未能读取这份录像，请核对格式和版本。'},status_code=422)
