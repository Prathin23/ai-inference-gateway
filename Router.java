import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.Executors;

/** Internal scoring service. The gateway supplies observed metrics and projected prices. */
public class Router {
    record Candidate(String name,double price,double latency,double failure,double quality) {
        double score(String goal){
            double cost=price/10.0, delay=Math.log1p(latency/100.0);
            return 5*failure+switch(goal){
                case "speed" -> 1.6*delay + .15*cost - .25*quality;
                case "quality" -> .1*delay + .05*cost - 4*quality;
                case "cost" -> .1*delay + 2*cost - .1*quality;
                default -> .6*delay + .5*cost - 1.5*quality;
            };
        }
    }

    static String rank(String input){
        String[] lines=input.split("\n");
        var models=new ArrayList<Candidate>();
        for(int i=1;i<lines.length;i++){
            String[] v=lines[i].split(",");
            models.add(new Candidate(v[0],Double.parseDouble(v[1]),Double.parseDouble(v[2]),
                Double.parseDouble(v[3]),Double.parseDouble(v[4])));
        }
        models.sort(Comparator.comparingDouble(c->c.score(lines[0])));
        return String.join(",",models.stream().map(Candidate::name).toList());
    }

    public static void main(String[] args) throws Exception {
        var server=HttpServer.create(new InetSocketAddress(9000),32);
        server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
        server.createContext("/rank",exchange->{
            try(exchange){
                byte[] body=exchange.getRequestBody().readNBytes(4096);
                var answer=rank(new String(body,StandardCharsets.UTF_8)).getBytes(StandardCharsets.UTF_8);
                exchange.sendResponseHeaders(200,answer.length);
                exchange.getResponseBody().write(answer);
            }
        });
        server.start();
    }
}
