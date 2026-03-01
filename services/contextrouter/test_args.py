def foo(key=None, **kwargs):
    print("foo", key, kwargs)

def bar(*, **kwargs):
    model_key = kwargs.pop("key", None)
    foo(key=model_key, **kwargs)

bar(key="hello")
