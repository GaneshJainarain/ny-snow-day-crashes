"""Run every storm and county through the app and fail on any error. Run: python test_app.py"""
from streamlit.testing.v1 import AppTest

app = AppTest.from_file("app.py", default_timeout=60).run()
assert not app.exception, app.exception
for i in range(len(app.selectbox[0].options)):
    app.selectbox[0].select_index(i).run()
    assert not app.exception, app.exception
    print(app.selectbox[0].options[i], app.metric[0].value)
for i in range(len(app.selectbox[1].options)):
    app.selectbox[1].select_index(i).run()
    assert not app.exception, (app.selectbox[1].options[i], app.exception)
print(len(app.selectbox[1].options), "county views ok")
