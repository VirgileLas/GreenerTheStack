package io.spring;

import io.micrometer.core.instrument.MeterRegistry;
import javax.sql.DataSource;
import net.ttddyy.dsproxy.support.ProxyDataSourceBuilder;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.config.BeanPostProcessor;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.config.annotation.web.configuration.WebSecurityCustomizer;
import org.springframework.web.context.request.RequestAttributes;
import org.springframework.web.context.request.RequestContextHolder;
import org.springframework.web.servlet.HandlerMapping;

/** Banc green audit : requêtes SQL par route (injecté au build du banc, absent du dépôt). */
@Configuration
public class BenchMetrics {
  @Bean
  public static BeanPostProcessor sqlCounter(ObjectProvider<MeterRegistry> registry) {
    return new BeanPostProcessor() {
      @Override
      public Object postProcessAfterInitialization(Object bean, String name) {
        if (!(bean instanceof DataSource)) {
          return bean;
        }
        return ProxyDataSourceBuilder.create((DataSource) bean)
            .afterQuery(
                (info, queries) -> {
                  RequestAttributes a = RequestContextHolder.getRequestAttributes();
                  Object uri =
                      a == null
                          ? null
                          : a.getAttribute(
                              HandlerMapping.BEST_MATCHING_PATTERN_ATTRIBUTE,
                              RequestAttributes.SCOPE_REQUEST);
                  registry
                      .getObject()
                      .counter("sql_queries", "uri", uri == null ? "other" : uri.toString())
                      .increment(queries.size());
                })
            .build();
      }
    };
  }

  @Bean
  public WebSecurityCustomizer actuatorOpen() {
    return web -> web.ignoring().antMatchers("/actuator/**");
  }
}
