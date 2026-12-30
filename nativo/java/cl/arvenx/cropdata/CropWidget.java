package cl.arvenx.cropdata;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.RemoteViews;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.net.HttpURLConnection;
import java.net.URL;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/**
 * Widget de pantalla de inicio: temperatura, lluvia y viento de las próximas horas.
 * Baja su propio pronóstico de Open-Meteo para el lugar y el modelo que la app dejó en sus preferencias,
 * así se actualiza aunque la app esté cerrada. Sin señal muestra lo último que bajó.
 */
public class CropWidget extends AppWidgetProvider {
    public static final String PREFS = "cropdata_widget";
    static final int COLUMNAS = 8;

    @Override
    public void onUpdate(final Context ctx, final AppWidgetManager mgr, final int[] ids) {
        final PendingResult pendiente = goAsync();
        new Thread(new Runnable() {
            public void run() {
                try {
                    RemoteViews v = armar(ctx, true);
                    for (int id : ids) mgr.updateAppWidget(id, v);
                } catch (Throwable t) {
                    android.util.Log.w("CropWidget", "No se pudo actualizar", t);
                } finally {
                    pendiente.finish();
                }
            }
        }).start();
    }

    /** La app lo llama al cambiar de lugar, de modelo o al bajar un pronóstico nuevo. */
    public static void actualizar(Context ctx) {
        AppWidgetManager mgr = AppWidgetManager.getInstance(ctx);
        int[] ids = mgr.getAppWidgetIds(new ComponentName(ctx, CropWidget.class));
        if (ids.length == 0) return;
        Intent i = new Intent(ctx, CropWidget.class);
        i.setAction(AppWidgetManager.ACTION_APPWIDGET_UPDATE);
        i.putExtra(AppWidgetManager.EXTRA_APPWIDGET_IDS, ids);
        ctx.sendBroadcast(i);
    }

    /** Para la prueba en el emulador: dibuja el widget en un PNG. Llamar fuera del hilo principal. */
    public static String dibujar(Context ctx, String ruta) {
        try {
            RemoteViews rv = armar(ctx, true);
            FrameLayout padre = new FrameLayout(ctx);
            View v = rv.apply(ctx, padre);
            float d = ctx.getResources().getDisplayMetrics().density;
            int w = (int) (360 * d), h = (int) (170 * d);
            v.measure(View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY),
                      View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY));
            v.layout(0, 0, w, h);
            Bitmap b = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
            v.draw(new Canvas(b));
            FileOutputStream out = new FileOutputStream(ruta);
            b.compress(Bitmap.CompressFormat.PNG, 100, out);
            out.close();
            return "ok";
        } catch (Throwable t) {
            return "error: " + t;
        }
    }

    static int id(Context ctx, String tipo, String nombre) {
        return ctx.getResources().getIdentifier(nombre, tipo, ctx.getPackageName());
    }

    static String bajar(String url) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(15000);
        c.setReadTimeout(20000);
        c.setRequestProperty("User-Agent", "CropData");
        try {
            if (c.getResponseCode() != 200) throw new Exception("HTTP " + c.getResponseCode());
            BufferedReader r = new BufferedReader(new InputStreamReader(c.getInputStream(), "UTF-8"));
            StringBuilder s = new StringBuilder();
            String l;
            while ((l = r.readLine()) != null) s.append(l);
            return s.toString();
        } finally {
            c.disconnect();
        }
    }

    static String glifo(int codigo, boolean dia) {
        if (codigo >= 95) return "⛈";
        if (codigo >= 71 && codigo <= 86 && codigo != 80 && codigo != 81 && codigo != 82) return "❄";
        if (codigo >= 51) return "🌧";
        if (codigo >= 45) return "🌫";
        if (codigo >= 3) return "☁";
        if (codigo >= 1) return dia ? "⛅" : "☁";
        return dia ? "☀" : "☾";
    }

    static RemoteViews armar(Context ctx, boolean red) throws Exception {
        SharedPreferences p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        String lat = p.getString("lat", "-39.542"), lon = p.getString("lon", "-72.509");
        String nombre = p.getString("nombre", "Malalhue"), modelo = p.getString("modelo", "ecmwf_ifs");
        String nomModelo = p.getString("nombre_modelo", "ECMWF"), altura = p.getString("altura", "modelo");
        String json = null, hora = p.getString("hora", "");
        if (red) {
            try {
                json = bajar("https://api.open-meteo.com/v1/forecast?latitude=" + lat + "&longitude=" + lon
                        + "&hourly=temperature_2m,precipitation,wind_speed_10m,weather_code,is_day"
                        + "&daily=temperature_2m_max,temperature_2m_min&forecast_days=3&timezone=auto&models=" + modelo
                        + ("modelo".equals(altura) ? "&elevation=nan" : ""));
                hora = new SimpleDateFormat("HH:mm", Locale.US).format(new Date());
                p.edit().putString("json", json).putString("hora", hora).putString("json_lugar", lat + "," + lon + "," + modelo).apply();
            } catch (Exception e) {
                json = null;
            }
        }
        if (json == null && (lat + "," + lon + "," + modelo).equals(p.getString("json_lugar", ""))) json = p.getString("json", null);

        String pkg = ctx.getPackageName();
        RemoteViews v = new RemoteViews(pkg, id(ctx, "layout", "cropdata_widget"));
        v.setTextViewText(id(ctx, "id", "w_lugar"), nombre);
        Intent abrir = ctx.getPackageManager().getLaunchIntentForPackage(pkg);
        if (abrir != null) {
            v.setOnClickPendingIntent(id(ctx, "id", "w_raiz"),
                    PendingIntent.getActivity(ctx, 0, abrir, PendingIntent.FLAG_UPDATE_CURRENT | 67108864 /* FLAG_IMMUTABLE */));
        }
        int col = id(ctx, "id", "w_columnas");
        v.removeAllViews(col);
        if (json == null) {
            v.setTextViewText(id(ctx, "id", "w_info"), "Sin señal: abre la app con conexión");
            v.setTextViewText(id(ctx, "id", "w_hoy"), "");
            return v;
        }
        JSONObject o = new JSONObject(json);
        JSONObject h = o.getJSONObject("hourly");
        JSONArray t = h.getJSONArray("time"), te = h.getJSONArray("temperature_2m"), pp = h.getJSONArray("precipitation"),
                vv = h.getJSONArray("wind_speed_10m"), wc = h.optJSONArray("weather_code"), dia = h.optJSONArray("is_day");
        JSONObject d = o.getJSONObject("daily");
        int offset = o.optInt("utc_offset_seconds", 0);
        long ahora = System.currentTimeMillis() / 1000 + offset;  // hora local del lugar, en segundos "sin zona"
        SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm", Locale.US);
        f.setTimeZone(java.util.TimeZone.getTimeZone("UTC"));
        int i0 = 0;
        for (int i = 0; i < t.length(); i++) {
            if (f.parse(t.getString(i)).getTime() / 1000 + 3599 >= ahora) { i0 = i; break; }
        }
        int paso = p.getInt("paso", 3);
        int n = 0;
        for (int i = i0; i < t.length() && n < COLUMNAS; i += paso) {
            if (te.isNull(i)) break;
            RemoteViews c = new RemoteViews(pkg, id(ctx, "layout", "cropdata_widget_col"));
            double lluvia = 0;  // lo que cae en el tramo que empieza a esa hora
            for (int k = i + 1; k <= i + paso && k < pp.length(); k++) lluvia += pp.optDouble(k, 0);
            c.setTextViewText(id(ctx, "id", "c_hora"), n == 0 ? "Ahora" : t.getString(i).substring(11, 13) + " h");
            c.setTextViewText(id(ctx, "id", "c_icono"),
                    glifo(wc == null ? 0 : wc.optInt(i, 0), dia == null || dia.optInt(i, 1) == 1));
            c.setTextViewText(id(ctx, "id", "c_temp"), Math.round(te.getDouble(i)) + "°");
            c.setTextViewText(id(ctx, "id", "c_lluvia"), lluvia < 0.05 ? "–" : (lluvia < 10 ? String.format(Locale.US, "%.1f", lluvia).replace('.', ',') : String.valueOf(Math.round(lluvia))));
            c.setTextViewText(id(ctx, "id", "c_viento"), String.valueOf(Math.round(vv.optDouble(i, 0))));
            v.addView(col, c);
            n++;
        }
        String hoy = Math.round(d.getJSONArray("temperature_2m_min").optDouble(0, 0)) + "° / "
                + Math.round(d.getJSONArray("temperature_2m_max").optDouble(0, 0)) + "°";
        v.setTextViewText(id(ctx, "id", "w_hoy"), "Hoy " + hoy);
        v.setTextViewText(id(ctx, "id", "w_info"), nomModelo + " · cada " + paso + " h · mm y km/h · " + hora);
        return v;
    }
}
