package simulator;

import static org.robolectric.Shadows.shadowOf;

import android.app.Activity;
import android.os.Bundle;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.Looper;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;

/**
 * REQ-067 (#547) TPKG-EMU-02 simulator route harness: a real Android
 * Activity + Views UI running on the JVM under Robolectric, no phone
 * VM, no ROM. Semantic UI tree first; first-frame and test verdicts
 * named; stdin full control (tree/click/type/verdict/quit) chosen
 * after launch by the template controller; every line is a log line
 * the controller streams realtime to Grafana.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 34, manifest = Config.NONE)
public class SimulatorHarnessTest {

  public static class AppActivity extends Activity {
    TextView counter;
    TextView greeting;
    EditText name;
    int count;

    @Override
    protected void onCreate(Bundle saved) {
      super.onCreate(saved);
      LinearLayout root = new LinearLayout(this);
      root.setOrientation(LinearLayout.VERTICAL);
      root.setContentDescription("root");
      TextView title = new TextView(this);
      title.setText("Sherbo GSI simulator");
      title.setContentDescription("title");
      counter = new TextView(this);
      counter.setText("Count: 0");
      counter.setContentDescription("counter");
      Button inc = new Button(this);
      inc.setText("Increment");
      inc.setContentDescription("inc");
      inc.setOnClickListener(v -> {
        count++;
        counter.setText("Count: " + count);
        log("click inc count=" + count);
      });
      name = new EditText(this);
      name.setHint("Name");
      name.setContentDescription("name");
      greeting = new TextView(this);
      greeting.setText("Hello");
      greeting.setContentDescription("greeting");
      // greeting is driven by the app's own text-change handler:
      // typing must exercise it, never a direct greeting write
      name.addTextChangedListener(new TextWatcher() {
        @Override public void beforeTextChanged(
            CharSequence s, int start, int count, int after) {}
        @Override public void onTextChanged(
            CharSequence s, int start, int before, int count) {}
        @Override public void afterTextChanged(Editable s) {
          greeting.setText("Hello " + s);
          log("greeting-handler text=" + s);
        }
      });
      root.addView(title);
      root.addView(counter);
      root.addView(inc);
      root.addView(name);
      root.addView(greeting);
      setContentView(root);
    }
  }

  static void log(String line) {
    System.out.println("SIMULATOR log " + line);
    System.out.flush();
  }

  static void out(String line) {
    System.out.println(line);
    System.out.flush();
  }

  static int countNodes(View view) {
    int count = 1;
    if (view instanceof ViewGroup) {
      ViewGroup group = (ViewGroup) view;
      for (int i = 0; i < group.getChildCount(); i++) {
        count += countNodes(group.getChildAt(i));
      }
    }
    return count;
  }

  static void printTree(Activity activity) {
    View decor = activity.getWindow().getDecorView();
    StringBuilder nodes = new StringBuilder();
    appendTree(decor, nodes);
    out("SIMULATOR ui-tree nodes=" + countNodes(decor)
        + " semantic=[" + nodes + "]");
  }

  static void appendTree(View view, StringBuilder nodes) {
    String desc = view.getContentDescription() == null
        ? "" : view.getContentDescription().toString();
    String text = view instanceof TextView
        ? ((TextView) view).getText().toString().replace(' ', '_') : "";
    if (nodes.length() > 0) {
      nodes.append(',');
    }
    nodes.append('{').append(view.getClass().getSimpleName())
        .append(" desc=").append(desc)
        .append(" text=").append(text)
        .append(" clickable=").append(view.isClickable())
        .append(" editable=").append(view instanceof EditText)
        .append('}');
    if (view instanceof ViewGroup) {
      ViewGroup group = (ViewGroup) view;
      for (int i = 0; i < group.getChildCount(); i++) {
        appendTree(group.getChildAt(i), nodes);
      }
    }
  }

  static View findByDesc(View view, String desc) {
    if (desc.equals(String.valueOf(view.getContentDescription()))) {
      return view;
    }
    if (view instanceof ViewGroup) {
      ViewGroup group = (ViewGroup) view;
      for (int i = 0; i < group.getChildCount(); i++) {
        View found = findByDesc(group.getChildAt(i), desc);
        if (found != null) {
          return found;
        }
      }
    }
    return null;
  }

  @Test
  public void harness() throws Exception {
    ActivityController<AppActivity> controller =
        Robolectric.buildActivity(AppActivity.class)
            .create().start().resume();
    AppActivity activity = controller.get();
    shadowOf(Looper.getMainLooper()).idle();
    View decor = activity.getWindow().getDecorView();
    decor.measure(
        View.MeasureSpec.makeMeasureSpec(720, View.MeasureSpec.EXACTLY),
        View.MeasureSpec.makeMeasureSpec(1280, View.MeasureSpec.EXACTLY));
    decor.layout(0, 0, 720, 1280);
    shadowOf(Looper.getMainLooper()).idle();
    // first frame means drawn, not only measured/laid out: draw
    // the whole decor tree onto a real canvas before claiming it
    Bitmap frame = Bitmap.createBitmap(
        720, 1280, Bitmap.Config.ARGB_8888);
    decor.draw(new Canvas(frame));
    shadowOf(Looper.getMainLooper()).idle();
    out("SIMULATOR first-frame resumed=true draw=canvas width="
        + decor.getWidth()
        + " height=" + decor.getHeight()
        + " activity=AppActivity engine=robolectric vm=none rom=none");
    printTree(activity);
    log("ready stdin-control=tree,click,type,verdict,quit");
    BufferedReader stdin = new BufferedReader(new InputStreamReader(
        System.in, StandardCharsets.UTF_8));
    String line;
    while ((line = stdin.readLine()) != null) {
      String cmd = line.trim();
      String[] parts = cmd.split("\\s+", 3);
      String verb = parts.length > 0 ? parts[0] : "";
      boolean ok = true;
      switch (verb) {
        case "tree":
          printTree(activity);
          break;
        case "click": {
          View target = parts.length > 1
              ? findByDesc(decor, parts[1]) : null;
          ok = target != null && target.performClick();
          shadowOf(Looper.getMainLooper()).idle();
          break;
        }
        case "type": {
          View target = parts.length > 1
              ? findByDesc(decor, parts[1]) : null;
          if (target instanceof EditText && parts.length > 2) {
            ((EditText) target).setText(parts[2]);
            log("type desc=" + parts[1] + " text=" + parts[2]);
          } else {
            ok = false;
          }
          shadowOf(Looper.getMainLooper()).idle();
          break;
        }
        case "verdict": {
          boolean pass = "Count: 1".equals(
                  activity.counter.getText().toString())
              && "Sherbo".equals(activity.name.getText().toString())
              && "Hello Sherbo".equals(
                  activity.greeting.getText().toString());
          out("SIMULATOR test-verdict name=app-ui "
              + (pass ? "PASS" : "FAIL")
              + " counter=" + activity.counter.getText()
                  .toString().replace(' ', '_')
              + " greeting=" + activity.greeting.getText()
                  .toString().replace(' ', '_'));
          break;
        }
        case "quit":
          out("SIMULATOR ack cmd=quit ok=true");
          controller.pause().stop().destroy();
          log("teardown activity-destroyed");
          return;
        default:
          ok = false;
          log("unknown-command cmd=" + cmd);
          break;
      }
      out("SIMULATOR ack cmd=" + verb + " ok=" + ok);
    }
    controller.pause().stop().destroy();
  }
}
