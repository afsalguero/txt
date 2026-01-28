import os
MODEL_PATH = os.path.join(os.path.dirname(__file__), "..", "models", "model.h5")

def get_prob_up_stub(df):
    return 0.7

def get_prob_up(df):
    if not os.path.exists(MODEL_PATH):
        return get_prob_up_stub(df)
    try:
        import tensorflow as tf
        model = tf.keras.models.load_model(MODEL_PATH)
        last = df["close"].tail(24).values.reshape(1,24,1)
        p = float(model.predict(last, verbose=0)[0][0])
        return p
    except Exception:
        return get_prob_up_stub(df)
